"""A short-lived local app-server connection to one separately recorded visit."""
from __future__ import annotations

import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path
import select
import signal
import stat
import subprocess
import time
import tempfile
import tomllib

from ._files import no_links, read_regular
from ._managed_native import _binary_digest
from ._native import NativeClient
from ._websocket import MAX_MESSAGE
from .contracts import native_id, encoded
from .errors import WorkbenchError, require


class _Stdio:
    def __init__(self, executable, cwd, home, catalog=None):
        env = os.environ.copy()
        for key in ("CODEX_THREAD_ID", "CODEX_SESSION_ID", "WB_AGENT_VISIT_CONFIG"):
            env.pop(key, None)
        env["CODEX_HOME"] = str(home)
        options = [str(executable), "--disable", "plugins", "--disable", "remote_plugin", "-c", "agents.max_depth=0"]
        if catalog:
            options.extend(["-c", "model_catalog_json=" + json.dumps(str(catalog))])
        self.process = subprocess.Popen(
            [*options, "app-server"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=cwd,
            start_new_session=True,
        )
        self.closed = False
        self.buffer = bytearray()
        self.tool_request = None

    def send_text(self, message):
        self.process.stdin.write(message.encode("utf-8") + b"\n")
        self.process.stdin.flush()

    def recv_text(self):
        while True:
            raw = self._line()
            packet = json.loads(raw)
            if packet.get("method") != "item/tool/call" or "id" not in packet:
                return raw
            try:
                if self.tool_request is None:
                    raise ValueError("Unbound tool caller")
                body = encoded(self.tool_request(packet["params"])).decode()
                ok = True
            except (ValueError, KeyError, TypeError, OSError, ArithmeticError):
                body = "The host refused this tool call or its arguments."
                ok = False
            self.send_text(json.dumps({"id": packet["id"], "result": {"success": ok,
                           "contentItems": [{"type": "inputText", "text": body}]}}))

    def _line(self):
        deadline = time.monotonic() + 30
        while b"\n" not in self.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.process.stdout], [], [], remaining)[0]:
                raise TimeoutError("Native read timed out")
            chunk = os.read(self.process.stdout.fileno(), 65536)
            if not chunk or len(self.buffer) + len(chunk) > MAX_MESSAGE + 65536:
                raise ValueError("Invalid native frame")
            self.buffer.extend(chunk)
        newline = self.buffer.index(b"\n")
        raw = self.buffer[:newline]
        del self.buffer[:newline + 1]
        return raw.decode()

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        # The private app-server may finish before one of its helper children exits.
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


def _check_binary(path, expected):
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o022 and os.access(path, os.X_OK),
            "visit_runtime_changed", "Expected an admitted executable without shared write access.")
    identity = (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)
    require(_binary_digest(path, identity) == expected, "visit_runtime_changed",
            "The selected native executable edition changed.")


def tool_executable(route):
    executable = no_links(route["executable"])
    _check_binary(executable, route["sha256"])
    bundle = route.get("tool_bundle")
    if bundle is None:
        return executable
    require(type(bundle) is dict and set(bundle) == {"executable", "code_mode_host_sha256"},
            "invalid_policy", "Pin the visitor executable and its matching code-mode host.")
    selected = no_links(bundle["executable"])
    directory = selected.parent
    info = directory.stat()
    require(selected.name == "codex" and info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o022
            and {p.name for p in directory.iterdir()} == {"codex", "codex-code-mode-host"},
            "visit_runtime_changed", "Use a dedicated visitor directory with its two approved binaries.")
    _check_binary(selected, route["sha256"])
    _check_binary(no_links(directory / "codex-code-mode-host"), bundle["code_mode_host_sha256"])
    return selected


@lru_cache(maxsize=4)
def _catalog_bytes(executable, edition, home):
    # Derive only tool capabilities. Model identity, reasoning, tokenizer and protocol mode
    # continue to come from this exact installed vendor edition.
    response = subprocess.run([str(executable), "debug", "models", "--bundled"], cwd=home,
                              env={**os.environ, "CODEX_HOME": str(home)}, check=True, timeout=15,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    catalog = json.loads(response.stdout)
    for model in catalog["models"]:
        model.update(experimental_supported_tools=[], multi_agent_version=None,
                     multi_agent_reasoning_effort=None, apply_patch_tool_type=None)
    return encoded(catalog)


def _private_catalog(executable, sha256, home):
    payload = _catalog_bytes(executable, sha256, home)
    path = no_links(home / ("visitor-models-" + hashlib.sha256(payload).hexdigest() + ".json"))
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=home, delete=False) as f:
            try:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
                os.replace(f.name, path)
            finally:
                Path(f.name).unlink(missing_ok=True)
    require(read_regular(path, len(payload)) == payload, "visit_runtime_changed", "Private visitor model catalogue changed.")
    return path


class VisitNative(NativeClient):
    user_agent_prefix = "wb-python"
    versions = {"0.175.0"}
    write_methods = frozenset({"thread/start", "thread/resume", "turn/start", "turn/interrupt"})

    def __init__(self, route, cwd):
        self.cwd = str(no_links(cwd))
        self.tools = None
        self.active_turn = None
        executable = tool_executable(route)
        home = no_links(route["home"])
        config = read_regular(home / "config.toml", 262144)
        require(hashlib.sha256(config).hexdigest() == route["config_sha256"],
                "visit_runtime_changed", "The approved provider and runtime configuration changed.")
        conf = tomllib.loads(config.decode())
        require(not conf.get("mcp_servers") and not conf.get("plugins") and not conf.get("hooks"),
                "visit_worker_scope", "Use a dedicated visitor home with no MCP servers, plugins or hooks.")
        catalog = _private_catalog(executable, route["sha256"], home)
        self.has_tool_bundle = bool(route.get("tool_bundle"))
        self.code_mode_models = {m["slug"] for m in json.loads(_catalog_bytes(executable, route["sha256"], home))["models"]
                                 if m.get("tool_mode") == "code_mode_only"}
        super().__init__(None, _transport=_Stdio(executable, cwd, home, catalog))
        if self.runtime_home != str(home):
            self.close()
            raise WorkbenchError("visit_runtime_changed", "The native process selected a different home.")

    def _options(self, settings):
        return dict(cwd=self.cwd, runtimeWorkspaceRoots=[self.cwd], sandbox="read-only",
                    approvalPolicy="never", model=settings["model"], modelProvider=settings["provider"],
                    config={"model_reasoning_effort": settings["effort"], "project_doc_max_bytes": 0,
                            "web_search": "disabled", "features.shell_tool": False, "features.hooks": False,
                            "features.multi_agent": False, "features.image_generation": False,
                            "features.view_image": False, "features.default_mode_request_user_input": False,
                            "features.goals": False},
                    baseInstructions="Investigate the requesting Profile's task as the visiting individual. "
                                     "Keep source knowledge, host evidence and your own conclusions distinguishable.",
                    developerInstructions="Use the explicitly supplied evidence and the host tools listed for this visit. No external actions.")

    def open(self, settings, previous):
        require(self.has_tool_bundle or settings["model"] not in self.code_mode_models or not (self.tools and self.tools.specs()),
                "visit_tool_bundle_required", "This model requires a pinned code-mode host for visitor tools.")
        opts = self._options(settings)
        if previous:
            result = self._call("thread/resume", dict(threadId=previous["thread"], excludeTurns=True, **opts))
        else:
            result = self._call("thread/start", dict(selectedCapabilityRoots=[], dynamicTools=self.tools.specs() if self.tools else [],
                                                    ephemeral=False, allowProviderModelFallback=False, **opts))
        t = self._member(result, "thread", mutation=True)
        worker = dict(thread=native_id(t["id"]), session=native_id(t["sessionId"]), cwd=self.cwd,
                      settings={"model": result.get("model"), "provider": result.get("modelProvider"),
                                "effort": result.get("reasoningEffort")})
        require(worker["settings"] == settings and t.get("cwd") == self.cwd
                and result.get("approvalPolicy") == "never" and result.get("sandbox", {}).get("type") == "readOnly"
                and result.get("sandbox", {}).get("networkAccess") is False and not result.get("instructionSources")
                and result.get("runtimeWorkspaceRoots") == [self.cwd]
                and (previous is None or worker == previous),
                "visit_worker_mismatch", "Native worker identity, scope or effective settings differ.")
        return worker

    def _turn_params(self, worker, operation, prompt):
        settings = worker["settings"]
        return dict(threadId=worker["thread"], clientUserMessageId=operation,
                        input=[dict(type="text", text=prompt, text_elements=[])],
                        cwd=self.cwd, runtimeWorkspaceRoots=[self.cwd], approvalPolicy="never",
                        model=settings["model"], effort=settings["effort"])

    def check_send(self, worker, operation, prompt):
        params = self._turn_params(worker, operation, prompt)
        require(len(encoded({"id": self._next_id + 1, "method": "turn/start", "params": params})) <= MAX_MESSAGE,
                "native_frame_limit", "This model-facing turn exceeds the native transport frame.")

    def send(self, worker, operation, prompt):
        result = self._call("turn/start", self._turn_params(worker, operation, prompt))
        turn = native_id(self._member(result, "turn", mutation=True)["id"])
        self.active_turn = (worker["thread"], turn)
        if self.tools:
            self._transport.tool_request = self._tool_request
        return turn

    def interrupt(self, worker, turn):
        require((worker["thread"], turn) == self.active_turn, "visit_worker_mismatch",
                "Only the accepted Turn in this worker can be interrupted.")
        self._call("turn/interrupt", {"threadId": worker["thread"], "turnId": turn})

    def _tool_request(self, data):
        require((data.get("threadId"), data.get("turnId")) == self.active_turn and not data.get("namespace"),
                "visit_tool_refused", "This tool call belongs to another visit.")
        return self.tools.call(data["tool"], data["arguments"])

    def result(self, worker, operation, prompt, *, turn_id=None, input_sha256=None):
        try:
            current = self._member(self._call("thread/read",
                         {"threadId": worker["thread"], "includeTurns": True}), "thread")
        except WorkbenchError as error:
            if error.code == "native_rejected":
                return None
            raise
        require(current["id"] == worker["thread"] and current["sessionId"] == worker["session"]
                and current["cwd"] == self.cwd, "visit_worker_mismatch", "Worker readback differs.")
        matches = [(turn, item) for turn in current.get("turns", []) for item in turn.get("items", [])
                   if item.get("type") == "userMessage" and item.get("clientId") == operation]
        if not matches:
            return None
        require(len(matches) == 1, "visit_ambiguous", "Several native effects have the same operation.")
        turn, item = matches[0]
        require(turn_id in (None, turn["id"]) and len(item["content"]) == 1
                and item["content"][0].get("type") == "text" and isinstance(item["content"][0].get("text"), str),
                "visit_input_changed", "Native input does not match the admitted request.")
        actual_hash = hashlib.sha256(item["content"][0]["text"].encode()).hexdigest()
        expected_hash = hashlib.sha256(prompt.encode()).hexdigest() if prompt is not None else input_sha256
        require(actual_hash == expected_hash, "visit_input_changed", "Actual model input digest differs.")
        if turn["status"] not in ("completed", "failed", "interrupted"):
            return None
        answers = [v["text"] for v in turn["items"] if v["type"] == "agentMessage" and v.get("text")]
        require(answers or turn["status"] != "completed", "visit_result_unavailable",
                "The settled native worker has no answer.")
        outcome = dict(worker=worker, operation=operation, turn=native_id(turn["id"]), disposition=turn["status"],
                       native_input_sha256=actual_hash, answer="\n".join(answers))
        calls = [{"tool": i["tool"], "status": i.get("status")} for i in turn["items"]
                 if i.get("type") == "dynamicToolCall" and i.get("tool") in ("wb_visit_artifact", "wb_visit_calculate")]
        reads = []
        for item in turn["items"]:
            if item.get("type") != "dynamicToolCall" or item.get("tool") != "wb_notebook_read" or item.get("status") != "completed":
                continue
            for content in item.get("contentItems") or []:
                if content.get("type") != "inputText":
                    continue
                try:
                    value = json.loads(content["text"])
                    if hashlib.sha256(value["text"].encode()).hexdigest() == value["sha256"]:
                        reads.append({k: value[k] for k in ("id", "edition", "first_line", "lines", "sha256")})
                except (KeyError, ValueError, TypeError):
                    continue
        if reads:
            outcome["notebook_reads"] = reads
        if calls:
            outcome["tool_calls"] = calls
        return outcome
