"""Finite Linux PTY exercise for the managed native Main and application Sub.

Pass an admitted native executable, Session Protocols helper and dispatcher
scripts. The ordinary dispatcher is registered only inside a temporary fixture.
The private worker, broker, client and HTTP model fixture use synthetic state.
"""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time

from native_fixture import Provider, ThreadingHTTPServer, digest, key, run
import wb_python
from wb_python._managed_native import ManagedNative
from wb_python.managed import ManagedStudies


CLIENT_UID = 65533
MAIN_PROMPT = "HELD-MAIN-CONTROL from the native terminal"
SUB_PROMPT = "Count the independent application samples."
SAMPLE_REPLY = "Four synthetic samples."
ANSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=4)


class Terminal:
    def __init__(self, process, master):
        self.process = process
        self.master = master
        self.output = bytearray()

    def pump(self, seconds=0.1):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not select.select([self.master], [], [], max(0, deadline - time.monotonic()))[0]:
                return
            try:
                block = os.read(self.master, 65536)
            except OSError:
                return
            if not block:
                return
            previous = len(self.output)
            self.output.extend(block)
            if len(self.output) > 2_000_000:
                raise AssertionError("Terminal output exceeded the fixture bound")
            for query, answer in ((b"\x1b[6n", b"\x1b[1;1R"), (b"\x1b[c", b"\x1b[?1;2c")):
                fragment = self.output[max(0, previous - len(query) + 1):]
                for _ in range(fragment.count(query)):
                    os.write(self.master, answer)

    def has(self, phrase, offset=0):
        plain = ANSI.sub(b"", self.output[offset:])
        return b"".join(phrase.encode().split()) in b"".join(plain.split())

    def wait(self, test, label, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.pump()
            if test():
                return
            if self.process.poll() is not None:
                break
        tail = ANSI.sub(b"", self.output[-1400:]).decode(errors="replace")
        raise AssertionError(f"{label} unavailable; exit={self.process.poll()}, screen={tail!r}")


@contextmanager
def terminal(command, cwd, env):
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 120, 0, 0))
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=slave,
            user=CLIENT_UID, group=CLIENT_UID, extra_groups=[], start_new_session=True,
        )
        try:
            yield Terminal(process, master)
        finally:
            stop(process)
    finally:
        os.close(slave)
        os.close(master)


def application(policy, env, action, *, expect_error=False, **data):
    result = subprocess.run(
        [sys.executable, "-m", "wb_python.managed_cli", "--policy", policy, action],
        cwd=policy.parent, env=env, input=json.dumps({"profile": "study", **data}),
        text=True, capture_output=True, timeout=10,
    )
    if expect_error:
        assert result.returncode == 3, (action, result.returncode, result.stdout)
        return json.loads(result.stdout)["error"]["code"]
    if result.returncode:
        raise AssertionError(f"Application {action} failed: {result.stdout} {result.stderr}")
    return json.loads(result.stdout)


def stage_dispatcher(base, scripts, frontend, selection, binary):
    runtime = base / "launcher"
    shutil.copytree(scripts, runtime, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # The foreground fixture UID imports these staged launcher modules. Source
    # checkout permissions can be owner-only; keep the broker policy private.
    for module in runtime.glob("*.py"):
        module.chmod(0o644)
    registry = base / "entrypoint.json"
    row = {"runtime": str(runtime), **selection}
    state = {"schema": "agent-plugins.codex-entrypoint.v1", "sandbox_name": "fixture",
             "native_executable": str(binary), "workspaces": {str(frontend): row}}
    registry.write_text(json.dumps(state))
    registry.chmod(0o644)
    (frontend / ".session-protocols").mkdir()
    (frontend / ".session-protocols/startup-guide.json").write_text(json.dumps({
        "schema": "agent-plugins.startup-guide.v1", "title": "Synthetic Profile overview",
    }))
    entry = base / "codex"
    entry.write_text(
        f"#!{Path(sys.executable).resolve()}\nimport sys\nsys.path.insert(0, {str(runtime)!r})\n"
        f"from codex_entrypoint import dispatch\ndispatch({str(registry)!r}, sys.argv[1:])\n"
    )
    entry.chmod(0o755)
    return entry, registry, state


def isolated_environment():
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "TERM": "xterm-256color",
            "HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1",
            "ALL_PROXY": "http://127.0.0.1:1", "NO_PROXY": "localhost,127.0.0.1",
            "PYTHONDONTWRITEBYTECODE": "1"}


def exercise(policy, workspace, route, provider, scripts, client_binary):
    base = policy.parent
    main = route["main_targets"]["study"]
    socket = base / "main.sock"
    frontend = base / "frontend"
    frontend.mkdir(mode=0o755)
    client_home = base / "client-home"
    client_home.mkdir(mode=0o700)
    os.chown(client_home, CLIENT_UID, CLIENT_UID)
    binary = client_binary or Path(route["native_executable"])
    # The TUI resolves its terminal settings locally. Keep all credentials,
    # persisted state, external proxies and inherited runtime IDs out of the run.
    common = isolated_environment()
    client_env = dict(common, HOME=str(client_home), CODEX_HOME=str(client_home),
                      SANDBOX_NAME="fixture")
    server_env = dict(common, HOME=str(workspace),
                      PYTHONPATH=str(Path(wb_python.__file__).resolve().parent.parent))
    (frontend / ".codex").mkdir()
    shutil.copyfile(workspace / ".codex/session-protocols.json", frontend / ".codex/session-protocols.json")
    selection = {"managed_main": {"profile": "study", "thread": main["thread"],
                                  "socket": str(socket), "peer_uid": os.geteuid()}}
    entry, registry, state = stage_dispatcher(base, scripts, frontend, selection, binary)
    with tempfile.TemporaryFile() as logs:
        server = subprocess.Popen(
            [sys.executable, "-m", "wb_python.main_tui", "--policy", policy, "--profile",
             "study", "--socket", socket, "--client-uid", str(CLIENT_UID)],
            cwd=base, env=server_env, stdout=logs, stderr=logs, start_new_session=True,
        )
        try:
            for _ in range(100):
                if socket.is_socket():
                    break
                if server.poll() is not None:
                    logs.seek(0)
                    raise AssertionError(f"Broker startup failed: {logs.read(2000)!r}")
                time.sleep(0.05)
            else:
                raise AssertionError("Broker startup timed out")
            peer = state["workspaces"][str(frontend)]["managed_main"]
            peer["peer_uid"] = route["worker_uid"]
            registry.write_text(json.dumps(state))
            count = len(provider.calls)
            with terminal([entry], frontend, client_env) as rejected:
                rejected.wait(lambda: rejected.process.poll() is not None, "wrong peer refusal", 6)
                assert rejected.process.returncode != 0 and not rejected.has("OpenAI Codex")
                assert rejected.has("Unexpected managed Main gateway peer UID")
            assert len(provider.calls) == count
            peer["peer_uid"] = os.geteuid()
            registry.write_text(json.dumps(state))
            with terminal([entry], frontend, client_env) as tui:
                result, scope = run_pair(tui, policy, route, provider, server_env)
                offset = len(tui.output)
                os.write(tui.master, b"/rename Prohibited fixture title")
                tui.pump(0.25)
                os.write(tui.master, b"\r")
                tui.wait(lambda: any(tui.has(word, offset) for word in
                                     ("unsupported_operation", "managed_destination_changed",
                                      "Failed to rename", "failed to rename", "thread/name/set failed")),
                         "thread title refusal", 4)
                result["title_change_refused"] = True
            with terminal([entry], frontend, client_env) as tui:
                tui.wait(lambda: tui.has(MAIN_PROMPT), "same Main before additional Thread")
                offset = len(tui.output)
                os.write(tui.master, b"/new")
                tui.pump(0.25)
                os.write(tui.master, b"\r")
                tui.wait(lambda: any(tui.has(word, offset) for word in
                                     ("unsupported_operation", "managed_destination_changed",
                                      "Failed to start", "failed to start", "thread/start failed")),
                         "additional Thread refusal", 4)
                assert len(provider.calls) == 3
                result["additional_thread_refused"] = True
            with terminal([entry, "--dangerously-bypass-approvals-and-sandbox"],
                          frontend, client_env) as resumed:
                resumed.wait(lambda: resumed.has(MAIN_PROMPT), "same Main on reattachment")
                assert resumed.has(SAMPLE_REPLY)
                result.update(fence_check(resumed, scope, policy, route, provider, server_env))
            result.update(client=subprocess.check_output([binary, "--version"], text=True).strip(),
                          client_sha256=digest(binary), reattachment_with_sandbox_bootstrap_flag=True)
            return result
        except Exception:
            logs.seek(0, os.SEEK_END)
            logs.seek(max(0, logs.tell() - 1500))
            print(logs.read().decode(errors="replace"), file=sys.stderr)
            raise
        finally:
            provider.release.set()
            stop(server)


def fence_check(tui, scope, policy, route, provider, env):
    main = route["main_targets"]["study"]
    assert application(policy, env, "attach", **scope)["thread"] == scope["thread"]
    before = len(provider.calls)
    with ManagedStudies.from_policy(policy) as owner:
        parking = key()
        begun = owner._action("study", "park-begin", operation=parking, activation=1,
                              thread=main["thread"], confirmation="Fence this fixture Main",
                              ui_closure_requested=False)
        assert begun["state"] == "QUIESCING"
        message = b"Reject this attached fixture prompt."
        offset = len(tui.output)
        os.write(tui.master, message)
        tui.pump(0.25)
        os.write(tui.master, b"\r")
        tui.wait(lambda: any(tui.has(word, offset) for word in
                             ("managed_main_closed", "managed_main_required", "managed_unavailable",
                              "request_not_authorized", "Main observation unavailable",
                              "Submission could not be confirmed")),
                 "connected Main received the parking refusal")
        denial = application(policy, env, "submit", **scope, operation=key(),
                             request={"message": "Reject this attached Sub prompt."}, expect_error=True)
        assert denial in {"managed_unavailable", "managed_main_closed", "managed_main_required"}
        assert len(provider.calls) == before == 3
        cancelled = owner._action("study", "cancel", operation=parking,
                                  confirmation="Complete fixture teardown")
        assert cancelled["state"] == "CANCELLED"
    retired = application(policy, env, "retire", **scope, operation=key(), summary="Verified fixture Sub")
    assert retired["state"] == "RETIRED"
    assert len(provider.calls) == before
    return {"main_reattached": True, "attached_main_parking_refusal": True,
            "attached_sub_parking_refusal": denial, "provider_calls_after_fence": 0,
            "sub_retirement": retired["state"]}


def run_pair(tui, policy, route, provider, env):
    main = route["main_targets"]["study"]
    tui.wait(lambda: tui.has("Fixture baseline"), "persisted Main history")
    assert tui.has("Synthetic Profile overview") and tui.has("Latest verified handoff")
    assert len(provider.calls) == 1
    os.write(tui.master, MAIN_PROMPT.encode())
    tui.pump(0.25)
    os.write(tui.master, b"\r")
    tui.wait(provider.waiting.is_set, "native Main provider request")
    observer = ManagedNative(route)
    try:
        assert observer.verify(**main) == "active"
        sub = application(policy, env, "open", activation=1, operation=key(),
                          task="Independent application Sub")
        scope = {"activation": 1, "thread": sub["thread"], "session": sub["session"]}
        assert scope["thread"] != main["thread"]
        sub_op = key()
        submitted = application(policy, env, "submit", **scope, operation=sub_op,
                                request={"message": SUB_PROMPT})
        for _ in range(50):
            answer = application(policy, env, "result", **scope, operation=sub_op)
            if answer["state"] == "completed":
                break
            time.sleep(0.05)
        assert answer["messages"] == [{"text": SAMPLE_REPLY}], answer
        assert observer.verify(**main) == "active" and not provider.release.is_set()
        assert len(provider.calls) == 3
        assert MAIN_PROMPT in json.dumps(provider.calls[1])
        assert SUB_PROMPT in json.dumps(provider.calls[2]) and MAIN_PROMPT not in json.dumps(provider.calls[2])
        tui.pump()
        offset = len(tui.output)
        provider.release.set()
        tui.wait(lambda: tui.has(SAMPLE_REPLY, offset), "Main reply rendered")
        items = observer.items(main["thread"], None)["data"]
        own = [r for r in items if r["item"].get("type") == "userMessage"
               and any(v.get("text") == MAIN_PROMPT for v in r["item"].get("content", []))]
        assert len(own) == 1
        operation = own[0]["item"]["clientId"]
        for _ in range(25):
            receipt = application(policy, env, "lookup", operation=operation)
            if receipt["state"] == "SETTLED":
                break
            time.sleep(0.1)
        assert receipt["state"] == "SETTLED", receipt
        assert receipt["thread"] == main["thread"] and receipt["session"] == main["session"]
        assert receipt["turn"] == own[0]["turnId"]
        return {"native": subprocess.check_output([route["native_executable"], "--version"], text=True).strip(),
                "binary_sha256": route["native_sha256"], "owner_sha256": route["profile_helper"]["sha256"],
                "entry": "registered dispatcher with no arguments on a PTY",
                "wrong_peer_rejected": True, "worker_uid": route["worker_uid"],
                "broker_uid": os.geteuid(), "client_uid": CLIENT_UID,
                "pre_enrollment_seed_provider_calls": 1, "total_provider_calls": len(provider.calls),
                "main": receipt, "main_reply_rendered": True, "sub": submitted,
                "sub_result": answer["state"],
                "main_active_during_application_sub": True}, scope
    finally:
        observer.close()


def ordinary(base, scripts, helper, binary, provider):
    base.chmod(0o711)
    home, workspace = base / "client-home", base / "ordinary"
    for path in (home, workspace):
        path.mkdir(mode=0o700)
        os.chown(path, CLIENT_UID, CLIENT_UID)
    env = dict(isolated_environment(), HOME=str(home), CODEX_HOME=str(home),
               XDG_RUNTIME_DIR=str(home), TMPDIR=str(home), SANDBOX_NAME="fixture")
    (home / "config.toml").write_text(f'''model="study-model"
model_provider="study"
check_for_update_on_startup=false
approval_policy="never"
web_search="disabled"
[model_providers.study]
name="offline fixture"
base_url="http://127.0.0.1:{provider.server_port}/v1"
wire_api="responses"
supports_websockets=false
[projects."{workspace}"]
trust_level="trusted"
[features]
shell_tool=false
multi_agent=false
goals=false
view_image=false
image_generation=false
default_mode_request_user_input=false
''')
    local_config = workspace / ".codex"
    local_config.mkdir()
    (local_config / "session-protocols.json").write_text(json.dumps({
        "schema": "agent-plugins.session-protocols.config.v1", "registry": "profiles.json",
        "bindings": "bindings.json", "profiles_root": "profiles", "state_root": "state",
        "runtime_work_root": "work", "enabled_features": ["profile_gate", "startup_summary",
                                                          "parking", "end_receipt"], "excluded_paths": [],
    }))
    user = dict(cwd=workspace, env=env, user=CLIENT_UID, group=CLIENT_UID, extra_groups=[],
                text=True, capture_output=True, timeout=25)
    def invoke(args):
        proc = subprocess.run(args, **user)
        if proc.returncode:
            raise AssertionError(f"Fixture command {args[1]} exited {proc.returncode}: "
                                 f"{proc.stdout[-700:]} {proc.stderr[-700:]}")
        return proc.stdout

    seed = invoke([binary, "--no-daemon", "exec", "--json", "--skip-git-repo-check",
                   "Ordinary fixture baseline"])
    starts = [event for line in seed.splitlines() if (event := json.loads(line)).get("type") == "thread.started"]
    assert len(starts) == 1 and len(provider.calls) == 1
    thread = starts[0]["thread_id"]
    owner = [sys.executable, str(helper), "--workspace", str(workspace)]
    invoke([*owner, "new", "--thread", thread, "--profile", "study", "--confirmation", "Fixture study"])
    (workspace / "body.org").write_text("Previously saved synthetic ordinary Main.")
    invoke([*owner, "save", "--thread", thread, "--body-file", "body.org", "--title", "Fixture handoff"])
    entry, registry, _ = stage_dispatcher(base, scripts, workspace, {}, binary)
    subprocess.run([sys.executable, base / "launcher/codex_entrypoint.py", "select-ordinary-main",
                    "--state", registry, "--workspace", workspace, "--profile", "study",
                    "--thread", thread, "--session", thread], check=True,
                   cwd=base, env=env, capture_output=True, timeout=5)
    prompt = "Continue the ordinary fixture samples."
    with terminal([entry], workspace, env) as tui:
        tui.wait(lambda: tui.has("Ordinary fixture baseline"), "ordinary Main history")
        assert tui.has("Synthetic Profile overview") and tui.has("Ordinary Main Profile")
        assert tui.has("Latest verified handoff")
        offset = len(tui.output)
        os.write(tui.master, prompt.encode())
        tui.pump(0.25)
        os.write(tui.master, b"\r")
        tui.wait(lambda: tui.has(SAMPLE_REPLY, offset), "ordinary Main reply")
    with terminal([entry, "--dangerously-bypass-approvals-and-sandbox"], workspace, env) as resumed:
        resumed.wait(lambda: resumed.has(prompt), "ordinary Main recovered typed history")
        assert resumed.has(SAMPLE_REPLY) and resumed.has(thread)
    direct = [body for body in provider.calls if any(
        prompt == part.get("text", "") for item in body.get("input", [])
        if type(item) is dict and item.get("role") == "user"
        for part in item.get("content", []) if type(part) is dict
    )]
    assert len(direct) == 1, (len(provider.calls), len(direct))
    return {"native": subprocess.check_output([binary, "--version"], text=True).strip(),
            "binary_sha256": digest(binary), "thread": thread,
            "profile": "study", "source": "isolated legacy Profile and native rollout",
            "ordinary_registered_launcher": True, "separate_pty_recovered_history": True,
            "reattachment_with_sandbox_bootstrap_flag": True,
            "provider": "loopback synthetic responder", "provider_calls": len(provider.calls)}


def stop_fixture_daemons(base):
    """Reap the version manager's detached native helpers in this one fixture home."""
    release_dir = base / "client-home/packages/app-server-daemon/releases"
    handles = []
    try:
        for process in Path("/proc").iterdir():
            if not process.name.isdecimal():
                continue
            try:
                if process.stat().st_uid != CLIENT_UID:
                    continue
                fd = os.pidfd_open(int(process.name))
                try:
                    exe = os.readlink(process / "exe").removesuffix(" (deleted)")
                    argv = (process / "cmdline").read_bytes().split(b"\0")
                    if (Path(exe).is_relative_to(release_dir) and Path(exe).name == "codex"
                            and (b"--managed-daemon" in argv or b"pid-update-loop" in argv)):
                        handles.append(fd)
                        fd = None
                finally:
                    if fd is not None:
                        os.close(fd)
            except (FileNotFoundError, ProcessLookupError):
                continue
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for fd in handles:
                if not select.select([fd], [], [], 0)[0]:
                    signal.pidfd_send_signal(fd, sig)
            if all(select.select([fd], [], [], 3)[0] for fd in handles):
                break
        if any(not select.select([fd], [], [], 0)[0] for fd in handles):
            raise RuntimeError("A fixture-owned native daemon did not exit")
        return len(handles)
    finally:
        for fd in handles:
            os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--client-binary", type=Path)
    parser.add_argument("--ordinary", action="store_true")
    parser.add_argument("--restart-worker", action="store_true")
    parser.add_argument("--helper", type=Path, required=True)
    parser.add_argument("--dispatcher-scripts", type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Use a disposable Linux broker capable of switching to both fixture UIDs.")
    scripts = args.dispatcher_scripts.resolve()
    sources = [Path(__file__), Path(__file__).with_name("native_fixture.py"),
               args.helper, scripts / "launch_codex.py", scripts / "codex_entrypoint.py",
               scripts / "managed_main_entry.py"]
    if not args.ordinary:
        package = Path(wb_python.__file__).parent
        sources.extend(package / name for name in
                       ("main_tui.py", "_main_session.py", "_managed_native.py"))
    pins = {p.name: digest(p) for p in sources}
    with tempfile.TemporaryDirectory(prefix="wb-tui-") as directory, ThreadingHTTPServer(
        ("127.0.0.1", 0), Provider
    ) as server:
        server.calls = []
        server.waiting = threading.Event()
        server.release = threading.Event()
        service = threading.Thread(target=server.serve_forever)
        service.start()
        try:
            if args.ordinary:
                try:
                    result = ordinary(Path(directory), scripts, args.helper.resolve(),
                                      args.binary.resolve(), server)
                finally:
                    detached = stop_fixture_daemons(Path(directory))
                result["detached_fixture_processes_stopped"] = detached
            else:
                result = run(args.binary.resolve(), args.helper.resolve(), Path(directory), server,
                             restart_before_main=args.restart_worker,
                             main_exercise=lambda *a: exercise(
                                 *a, scripts, args.client_binary and args.client_binary.resolve()
                             ))
            assert pins == {p.name: digest(p) for p in sources}, "Candidate changed during the fixture"
            result["source_sha256"] = pins
            print(json.dumps(result, indent=2))
        finally:
            server.release.set()
            server.shutdown()
            service.join()
