"""Finite Linux test of a real Codex worker with an offline study provider.

Run under an isolated privileged test broker with explicit native executable and
Session Protocols candidate helper. All sessions, roots and model responses are
new synthetic fixtures. A credential-free localhost HTTP peer records exactly
which selected text and tool definitions the native runtime sends.
"""

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from unittest.mock import patch

from wb_python import ProfileAccess, WorkbenchError
from wb_python._managed_native import ManagedNative
from wb_python.managed import ManagedStudies
from wb_python.profiles import pinned_module


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def key():
    return str(uuid.uuid4())


def put(path, data):
    path.write_text(json.dumps(data))
    path.chmod(0o600)


def await_result(study, scope, operation):
    for _ in range(120):
        val = study.result("study", *scope, operation)
        if val["state"] in ("completed", "failed", "interrupted"):
            return val
        time.sleep(0.1)
    raise RuntimeError("Native turn did not finish in the verifier window")


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def response_text(self, body):
        return "Four synthetic samples."

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.calls.append(body)
        if "HELD-MAIN-CONTROL" in json.dumps(body):
            self.server.waiting.set()
            if not self.server.release.wait(timeout=15):
                return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        text = self.response_text(body)
        msg = {
            "type": "message",
            "id": "msg_demo",
            "role": "assistant",
            "status": "completed",
            "content": [
                {
                    "type": "output_text",
                    "text": text,
                    "annotations": [],
                }
            ],
        }
        response = {
            "id": "resp_" + uuid.uuid4().hex,
            "object": "response",
            "status": "completed",
            "output": [msg],
            "model": "study-model",
            "created_at": int(time.time()),
            "usage": {"input_tokens": 8, "output_tokens": 4, "total_tokens": 12},
        }
        for event in (
            {
                "type": "response.created",
                "response": {**response, "status": "in_progress", "output": []},
            },
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**msg, "content": [], "status": "in_progress"},
            },
            {
                "type": "response.output_text.delta",
                "output_index": 0,
                "content_index": 0,
                "item_id": "msg_demo",
                "delta": text,
            },
            {"type": "response.output_item.done", "output_index": 0, "item": msg},
            {"type": "response.completed", "response": response},
        ):
            self.wfile.write(
                (
                    "event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n"
                ).encode()
            )
            self.wfile.flush()


def configure_roles(workspace, route, owner, script=None, *, profile="study"):
    root = workspace / "agents"
    root.mkdir(mode=0o700)
    api = pinned_module(owner, digest(owner), "_fixture_global")
    store = api.Store(root, create=True)
    try:
        store.create("P-Count", {"purpose": "Check the four abstract sample labels."})
        other = store.invoke("P-Count", "unrelated-fixture", "Prior independent case")[
            "id"
        ]
        store.note(
            "P-Count",
            other,
            "unrelated-fixture",
            "WITHHELD-GLOBAL-MEMORY",
            ["private-case"],
        )
        store.set_state("P-Count", other, "unrelated-fixture", "DONE")
        document = json.loads(store.master("P-Count")["document"])
        route["global_guests"] = dict(
            path=str(owner),
            sha256=digest(owner),
            root=str(root),
            profiles={
                profile: {
                    "P-Count": dict(
                        version=document["version"],
                        sha256=api.digest(document),
                        revision="grant-1",
                        actions=["discover", "assign", "use", "settle"],
                    )
                }
            },
        )
        if script is None:
            return None
        store.create(
            "P-Units",
            {
                "purpose": "Review synthetic units",
                "limits": ["Report the sample count only."],
            },
        )
    finally:
        store.close()
    affinity = pinned_module(script, digest(script), "_fixture_affinity")
    affinity.AffiliationStore.initialize(
        root, str(workspace), "fixture", excluded=()
    ).close()
    config = workspace / "affiliations.json"
    actions = "profile create foundation receipt manage-member enrol-member remove-member roster discover field assignment context dispatch status ordinal runtime-field complete"
    grants = [{"action": a, "match": {}} for a in actions.split()]
    put(
        config,
        dict(
            schema="wb.affiliation-policy.v1",
            root=str(root),
            workspace=str(workspace),
            catalogue="fixture",
            excluded=[],
            subjects=[
                dict(
                    subject=dict(
                        principal=route["principal"],
                        profile=profile,
                        destination=route["endpoint"],
                    ),
                    grants=grants,
                    required=[],
                    byte_limit=32000,
                )
            ],
        ),
    )
    config.with_suffix(".json.lock").touch(mode=0o600)
    with affinity.affiliated_session(
        config,
        workspace=str(workspace),
        profile=profile,
        activation=1,
        sub=route["caller"],
        caller=route["caller"],
        destination=route["endpoint"],
        principal=route["principal"],
    ) as (store, access):
        a = store.create(
            access,
            key(),
            "P-Units",
            1,
            "Unit check",
            "Synthetic protocol",
            "fixture review",
        )["individual"]
        store.membership(access, key(), a, True, 0, "enroll synthetic individual")
    route["affiliations"] = dict(
        path=str(script),
        sha256=digest(script),
        policy=str(config),
        global_sha256=digest(owner),
    )
    return a


def verify_guest(studies, policy, route, provider):
    from contextlib import closing
    import sqlite3

    guest = "P-Count"
    name = "Check sample labels using a guest role."
    settings = route["global_guests"]
    owner = pinned_module(
        settings["path"], settings["sha256"], "_fixture_guest_readback"
    )
    grant = settings["profiles"]["study"][guest]

    def catalogue():
        path = Path(settings["root"]) / "affiliations.sqlite3"
        if not path.exists():
            return None
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return [
                db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                for table in ("individual", "membership", "invocation")
            ]

    members = catalogue()
    with closing(owner.Store(settings["root"])) as db:
        prior = dict(db.instance(guest, 1))
        roster = studies.partners("study")
        assert {
            "kind": "global",
            "guest": guest,
            "foundation": guest,
            "version": grant["version"],
        } in roster
        opening = key()
        child = studies.open("study", 1, opening, name, partner=guest)
        scope = (1, child["thread"], child["session"])
        assert studies.open("study", 1, opening, name, partner=guest) == child
        assignment = child["assignment"]
        ident = int(assignment["assignment"].split("/")[1])
        actual = db.instance(guest, ident, child["session"])
        assert (actual["runtime_agent"], actual["state"], assignment["state"]) == (
            child["thread"],
            "ACTIVE",
            "PREPARED",
        )
        assert "runtime" not in assignment and json.loads(actual["memory"]) == []
        sibling = studies.open(
            "study", 1, key(), "Second deliberate guest study", partner=guest
        )
        sibling_scope = (1, sibling["thread"], sibling["session"])
        assert sibling["assignment"]["assignment"] != assignment["assignment"]
        assert (
            studies.retire("study", *sibling_scope, key(), "No Turn requested.")[
                "state"
            ]
            == "RETIRED"
        )
        operation = key()
        request = {
            "message": "Count these four samples.",
            "context": ["Selected synthetic excerpt: a b c d."],
        }
        native = studies._worker()
        send = native.begin_turn
        before = len(provider.calls)

        def lost(*args, **kwargs):
            send(*args, **kwargs)
            raise WorkbenchError(
                "acceptance_unknown",
                "Fixture lost acknowledgment.",
                acceptance_unknown=True,
            )

        with patch.object(native, "begin_turn", side_effect=lost):
            unknown = studies.submit("study", *scope, operation, request)
        assert (
            unknown["state"] == "EXECUTING"
            and studies.submit("study", *scope, operation, request) == unknown
        )
        assert studies.attach("study", *scope)["assignment"]["state"] == "SUBMITTING"
        try:
            studies.submit("study", *scope, key(), request)
        except WorkbenchError as error:
            assert error.code == "partner_pending"
        else:
            raise AssertionError("Another operation began before guest reconciliation.")
        result = await_result(studies, scope, operation)
        verified = studies.attach("study", *scope)["assignment"]
        assert (
            verified["state"] == "ACTIVE"
            and verified["runtime"] == verified["turn"] == result["turn"]
        )
        assert (
            result["messages"] == [{"text": "Four synthetic samples."}]
            and len(provider.calls) == before + 1
        )
        data = json.dumps(provider.calls[-1])
        assert all(
            v in data
            for v in (
                "Check the four abstract sample labels.",
                "Selected synthetic excerpt: a b c d.",
                "Count each synthetic symbol once.",
            )
        )
        assert all(
            v not in data
            for v in (
                "WITHHELD-GLOBAL-MEMORY",
                "PRIVATE-NONDISCLOSURE-SENTINEL",
                "WITHHELD-TOPIC",
            )
        )
        operations = studies.records("study", *scope)
        assert any(
            r.get("operation") == operation and r.get("turn") == result["turn"]
            for r in operations["records"]
        )
        assert all(
            r.keys() <= {"operation", "kind", "state", "turn"}
            for r in operations["records"]
        )
        assert len(studies.records("study", *scope, limit=1)["records"]) == 1
        assert all(
            r["operation"] != operation
            for r in studies.records("study", *sibling_scope)["records"]
        )
        for attempt in (
            lambda: studies.records("study", 1, child["thread"], sibling["session"]),
            lambda: studies.records("study", *scope, limit=33),
        ):
            try:
                attempt()
            except WorkbenchError:
                pass
            else:
                raise AssertionError("Out-of-scope operation listing succeeded.")
        grant["actions"] = ["settle"]
        put(policy, route)
        with ManagedStudies.from_policy(policy) as withdrawn:
            assert not any(
                row.get("guest") == guest for row in withdrawn.partners("study")
            )
            assert (
                next(
                    row
                    for row in withdrawn.status("study")["activities"]
                    if row["thread"] == child["thread"]
                )["assignment"]
                is None
            )
            for attempt in (
                lambda: withdrawn.submit("study", *scope, key(), request),
                lambda: withdrawn.result("study", *scope, operation),
            ):
                try:
                    attempt()
                except WorkbenchError:
                    pass
                else:
                    raise AssertionError("An offboarded Global guest released work.")
            grant.update(
                actions=["discover", "assign", "use", "settle"], revision="grant-2"
            )
            put(policy, route)
        with ManagedStudies.from_policy(policy) as regranted:
            try:
                regranted.submit("study", *scope, key(), request)
            except WorkbenchError:
                pass
            else:
                raise AssertionError(
                    "An earlier guest resumed under a new grant revision."
                )
        grant["actions"] = ["settle"]
        put(policy, route)
        with ManagedStudies.from_policy(policy) as withdrawn:
            closing_op = key()
            assert (
                withdrawn.retire(
                    "study", *scope, closing_op, "Verified four synthetic samples."
                )["state"]
                == "RETIRED"
            )
            assert (
                withdrawn.retire(
                    "study", *scope, closing_op, "Verified four synthetic samples."
                )["state"]
                == "RETIRED"
            )
        row = db.instance(guest, ident, child["session"])
        memory = json.loads(row["memory"])
        assert (
            row["state"] == "DONE"
            and len(memory) == 1
            and len(memory[0]["evidence"]) == 3
        )
        assert (
            prior == dict(db.instance(guest, 1))
            and catalogue() == members
            and len(provider.calls) == before + 1
        )
    grant["actions"] = ["discover", "assign", "use", "settle"]
    put(policy, route)
    return dict(
        assignment=verified,
        owner_terminal_state=row["state"],
        terminal_notes=len(memory),
        selected_operations=operations["records"],
        lost_ack=unknown["state"],
        offboard_dispatches=0,
        catalogue_unchanged=True,
        other_instance_unchanged=True,
        owner_snapshot_sha256=grant["sha256"],
    )


def verify_legacy_denials(route, profile_access, native, target, root):
    from wb_python import RequestReference, SessionReference, Workbench
    from wb_python.endpoint import Endpoint, OperatorPolicy
    from wb_python.receipts import ReceiptLog
    from wb_python.capacity import PROTOCOL

    thread, session = target["thread"], target["session"]
    conf = dict(
        schema="wb.python.endpoint-policy.v2",
        principal=route["principal"],
        profiles=["study"],
        operations=[
            "session.attach",
            "session.resume",
            "request.submit",
            "request.start",
            "request.status",
        ],
        threads={thread: "study"},
        workspace=route["workspace"],
        profile_helper=route["profile_helper"],
        native_socket=route["native_socket"],
        caller_thread=route["caller"],
        receipt_root=str(root),
        capacity={"role": "Ordinary"},
    )
    endpoint = Endpoint(OperatorPolicy.from_dict(conf), _profiles=profile_access)
    receipts = endpoint._receipt_log()
    endpoint._workbench = wb = Workbench(
        profile_access,
        allowed_threads=[thread],
        caller_thread=route["caller"],
        enabled_operations=["read", "resume", "submit", "start"],
        receipt_log=receipts,
        _native=native,
    )
    ref = SessionReference("study", thread, session, route["workspace"])
    prior = RequestReference(ref, "fixture-queue", key(), "f" * 64)
    handle = receipts.record(prior)
    for op in [
        lambda: wb.attach("study", thread, resume=True),
        lambda: wb.submit(ref, {"message": "withheld"}),
        lambda: wb.start(prior),
    ]:
        try:
            op()
        except WorkbenchError as error:
            assert error.code == "managed_route_required", error.code
        else:
            raise AssertionError("Legacy native effect admitted")
    args = dict(profile="study", thread_id=thread)
    v2 = dict(**args, session_id=session, policy_revision="0" * 64, action_id=key())
    for schema, name, args in [
        ("wb.python.remote.v1", "session.resume", args),
        (
            "wb.python.remote.v1",
            "request.submit",
            dict(**args, request={"message": "withheld"}),
        ),
        ("wb.python.remote.v1", "request.start", dict(request_handle=handle)),
        (
            PROTOCOL,
            "request.prepare",
            dict(**v2, bytes=12, sha256="f" * 64, resume=False),
        ),
        (
            PROTOCOL,
            "request.commit",
            dict(**v2, resume=False, inline={"message": "withheld"}),
        ),
    ]:
        reply = endpoint.handle(
            json.dumps(
                dict(schema=schema, id=key(), operation=name, arguments=args)
            ).encode()
        )
        assert reply.get("error", {}).get("code") == "managed_route_required", (
            name,
            reply,
        )
    return [
        "direct.resume",
        "direct.submit",
        "direct.start",
        "v1.resume",
        "v1.submit",
        "v1.start",
        "v2.prepare",
        "v2.commit",
    ]


def run(
    binary,
    helper,
    base,
    provider,
    affiliations=None,
    exercise=None,
    principal="reader",
    global_owner=None,
    main_exercise=None,
    restart_before_main=False,
):
    uid = 65534
    base.chmod(0o711)
    workspace = base / "private"
    workspace.mkdir(mode=0o700)
    shared = base / "allocations"
    shared.mkdir(mode=0o711)
    runtime = base / "worker"
    runtime.mkdir(mode=0o700)
    os.chown(runtime, uid, uid)
    (runtime / "config.toml").write_text("""model="study-model"
model_provider="study"
approval_policy="never"
web_search="disabled"
[model_providers.study]
name="Offline study fixture"
base_url="http://127.0.0.1:%s/v1"
wire_api="responses"
supports_websockets=false
[permissions.wb-study.filesystem]
":workspace_roots"="write"
[permissions.wb-study.network]
enabled=false
[features]
shell_tool=false
multi_agent=false
goals=false
view_image=false
image_generation=false
default_mode_request_user_input=false
""" % provider.server_port)
    (runtime / "config.toml").chmod(0o444)
    main_root = base / "main"
    main_root.mkdir(mode=0o700)
    os.chown(main_root, uid, uid)
    sock = runtime / "a.sock"
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(runtime),
        "CODEX_HOME": str(runtime),
        "TMPDIR": str(runtime),
        "LANG": "C.UTF-8",
    }
    route = dict(
        schema="wb.python.managed-local.v1",
        profiles=["study"],
        principal=principal,
        workspace=str(workspace),
        profile_helper=dict(path=str(helper), sha256=digest(helper)),
        native_socket=str(sock),
        native_executable=str(binary),
        native_sha256=digest(binary),
        runtime_home=str(runtime),
        native_work_root=str(shared),
        worker_uid=uid,
        config_sha256=digest(runtime / "config.toml"),
        endpoint="fixture-native",
        caller=key(),
        provider="study",
        model="study-model",
        retirement_scope="native-only",
    )
    policy = base / "route.json"
    put(policy, route)
    def start_worker():
        with (base / "worker.log").open("ab") as log:
            return subprocess.Popen(
                [str(binary), "app-server", "--listen", "unix://" + str(sock)],
                env=env, cwd=main_root, user=uid, group=uid, extra_groups=[],
                start_new_session=True, stdout=subprocess.DEVNULL, stderr=log,
            )

    def wait_socket(sp):
        for _ in range(100):
            if sock.exists():
                return
            if sp.poll() is not None:
                raise RuntimeError("Disposable worker failed to start")
            time.sleep(0.04)
        raise RuntimeError("Disposable worker socket unavailable")

    sp = start_worker()
    try:
        wait_socket(sp)
        route["native_socket"] = str(sock.resolve(strict=True))
        put(policy, route)
        n = ManagedNative(route)
        try:
            main = n.launch(str(main_root))
            if main_exercise is not None:
                # Resume requires a persisted rollout, as in an existing user Main.
                seed = n.begin_turn(
                    **main, cwd=str(main_root), operation=key(),
                    spec=__import__("wb_python").build_request({"message": "Fixture baseline"}),
                )
                for _ in range(100):
                    n.verify(**main, cwd=str(main_root))
                    if any(
                        ev["method"] == "turn/completed"
                        and ev["params"].get("turnId") == seed["turn"]
                        for ev in n.notifications()
                    ):
                        break
                    time.sleep(0.05)
                else:
                    raise AssertionError("Pre-enrollment fixture baseline did not finish")
        finally:
            n.close()
        cfg = dict(
            schema="agent-plugins.session-protocols.config.v1",
            registry="profiles.json",
            bindings="bindings.json",
            profiles_root="profiles",
            state_root="state",
            runtime_work_root="work",
            managed_policy="policy.json",
            single_main=True,
            enabled_features=[
                "profile_gate",
                "startup_summary",
                "parking",
                "end_receipt",
            ],
            excluded_paths=[],
        )
        (workspace / ".codex").mkdir()
        put(workspace / ".codex/session-protocols.json", cfg)
        (workspace / "work").mkdir()
        access = ProfileAccess(workspace, helper, route["profile_helper"]["sha256"])
        core = access._helper
        core.bind(
            workspace, cfg, main["thread"], "study", "Start synthetic fixture", True
        )
        (workspace / "body.org").write_text("Synthetic initial handoff.")
        saved = core.save(
            workspace, cfg, main["thread"], "body.org", "Synthetic initial state"
        )

        def evidence(name, obj):
            put(workspace / name, obj)
            return dict(path=name, sha256=digest(workspace / name))

        sentinel = workspace / "withheld.txt"
        sentinel.write_text("PRIVATE-NONDISCLOSURE-SENTINEL")
        denied = subprocess.run(
            ["/usr/bin/test", "-r", str(sentinel)], user=uid, group=uid, extra_groups=[]
        ).returncode
        assert denied == 1
        qual = evidence(
            "qualification.json",
            dict(
                schema="wb.managed-route-qualification.v1",
                workspace_root=str(workspace),
                profile_id="fixture-study",
                mode="private-broker",
                endpoints=["fixture-native"],
                all_writers_accounted=True,
                legacy_direct_writers=[],
                unsettled_prior_work=[],
                worker_uids=[uid],
                checks=[
                    evidence(
                        "probe.json",
                        dict(
                            peer_euid=uid,
                            private_marker_readable=False,
                            worker_sha256=route["native_sha256"],
                        ),
                    )
                ],
            ),
        )
        grants = {
            principal: dict(
                actions=["status", "connect", "submit", "write", "retire", "lookup"],
                endpoints=["fixture-native"],
            )
        }
        put(
            workspace / "policy.json",
            dict(
                schema="wb.managed-policy.v1",
                workspace_root=str(workspace),
                workspace_id="fixture",
                profiles={
                    "study": dict(
                        profile_id="fixture-study",
                        qualification=qual,
                        operators=[principal],
                        grants=grants,
                    )
                },
            ),
        )
        route["main_targets"] = {"study": dict(**main, cwd=str(main_root))}
        put(policy, route)
        with ManagedStudies.from_policy(
            policy, expected_principal=principal
        ) as studies:
            enrolled = studies.enroll(
                "study",
                key(),
                "Designate this observed native Main",
                core.binding_digest(core.bound(workspace, cfg, main["thread"])),
                digest(workspace / saved["handoff_path"]),
            )
            assert enrolled["state"] == "OPEN"
        context_file = workspace / "context.org"
        approved = "* Sample notation\nCount each synthetic symbol once.\n"
        context_file.write_text(
            approved
            + "** Restricted subtopic\nPRIVATE-NONDISCLOSURE-SENTINEL\n* Another reader\nWITHHELD-TOPIC\n"
        )
        context_file.chmod(0o600)
        route["profile_context"] = {
            "study": [
                dict(
                    id="counting",
                    path="context.org",
                    heading="* Sample notation",
                    source_sha256=digest(context_file),
                    section_sha256=hashlib.sha256(approved.encode()).hexdigest(),
                )
            ]
        }
        if global_owner is None and affiliations:
            global_owner = affiliations.with_name("agent_profiles.py")
        partner = (
            configure_roles(workspace, route, global_owner, affiliations)
            if global_owner
            else None
        )
        put(policy, route)
        if main_exercise is not None:
            if restart_before_main:
                sp.terminate()
                sp.wait(timeout=5)
                sp = start_worker()
                wait_socket(sp)
                assert sock.resolve(strict=True) == Path(route["native_socket"])
                reader = ManagedNative(route)
                try:
                    assert not reader.loaded(main["thread"])
                    assert reader.read_thread(main["thread"])["status"]["type"] == "notLoaded"
                finally:
                    reader.close()
            return dict(main_exercise(policy, workspace, route, provider),
                        worker_restarted_before_entry=restart_before_main)
        with ManagedStudies.from_policy(
            policy, expected_principal=principal
        ) as studies:
            assert (
                studies.profiles() == ["study"]
                and studies.status("study")["valid_main"]
            )
            mainop = key()
            main_spec = __import__("wb_python").build_request(
                {"message": "HELD-MAIN-CONTROL"}
            )
            core.managed_action(
                workspace,
                cfg,
                "study",
                principal,
                "submit",
                dict(
                    operation=mainop,
                    activation=1,
                    endpoint=route["endpoint"],
                    **main,
                    payload_sha256=main_spec.sha256
                ),
            )
            main_native = studies._worker()
            core.managed_effect(
                workspace,
                cfg,
                "study",
                principal,
                mainop,
                lambda: main_native.begin_turn(
                    **main, cwd=str(main_root), operation=mainop, spec=main_spec
                ),
            )
            assert (
                provider.waiting.wait(timeout=3)
                and main_native.verify(main["thread"], main["session"], str(main_root))
                == "active"
            )
            ticket = key()
            b = studies.open("study", 1, ticket, "Count synthetic samples.")
            scope = (1, b["thread"], b["session"])
            assert studies.open("study", 1, ticket, "Count synthetic samples.") == b
            assert studies.attach("study", *scope)["operation"] == ticket
            op = key()
            request = {"message": "Count these synthetic samples: a b c d."}
            accepted = studies.submit("study", *scope, op, request)
            assert studies.submit("study", *scope, op, request) == accepted
            result = await_result(studies, scope, op)
            assert result["messages"] == [{"text": "Four synthetic samples."}], result
            assert (
                main_native.verify(main["thread"], main["session"], str(main_root))
                == "active"
            )
            assert "Count each synthetic symbol once." in json.dumps(provider.calls[-1])
            assert "WITHHELD-TOPIC" not in json.dumps(
                provider.calls
            ) and "Restricted subtopic" not in json.dumps(provider.calls)
            frozen = context_file.read_bytes()
            context_file.write_bytes(frozen + b"Changed source edition.\n")
            before = len(provider.calls)
            for call in (
                lambda: studies.submit("study", *scope, key(), request),
                lambda: studies.result("study", *scope, op),
            ):
                try:
                    call()
                except WorkbenchError as error:
                    assert error.code == "managed_context_changed", error.code
                else:
                    raise AssertionError("Changed Profile source admitted.")
            assert len(provider.calls) == before
            context_file.write_bytes(frozen)
            provider.release.set()
            for _ in range(100):
                if (
                    main_native.verify(main["thread"], main["session"], str(main_root))
                    == "idle"
                ):
                    break
                time.sleep(0.025)
            main_native._call("thread/archive", {"threadId": main["thread"]})
            assert not main_native.loaded(main["thread"])
            assert (
                studies.status("study")["valid_main"]
                and studies.observe("study", *scope)["state"] == "idle"
            )
            uncertainty = key()
            real_send = main_native.begin_turn

            def lose_ack(*args, **kw):
                real_send(*args, **kw)
                raise WorkbenchError(
                    "acceptance_unknown",
                    "Synthetic loss after native acceptance.",
                    acceptance_unknown=True,
                )

            with patch.object(main_native, "begin_turn", side_effect=lose_ack):
                unknown = studies.submit("study", *scope, uncertainty, request)
            assert unknown["state"] == "EXECUTING" and unknown["acceptance_unknown"]
            assert studies.submit("study", *scope, uncertainty, request) == unknown
            recovered = await_result(studies, scope, uncertainty)
            assert (
                recovered["messages"] == result["messages"]
                and studies.lookup("study", uncertainty)["state"] == "SETTLED"
            )
            assert not main_native.loaded(main["thread"])
            retire = key()
            closed = studies.retire("study", *scope, retire, "Completed local fixture.")
            assert (
                closed["state"] == "RETIRED"
                and studies.lookup("study", retire)["summary"]
                == "Completed local fixture."
            )
            assert (
                studies.retire("study", *scope, retire, "Completed local fixture.")
                == closed
            )
            try:
                studies.submit("study", *scope, key(), request)
            except WorkbenchError:
                pass
            else:
                raise AssertionError("Fresh retired-target submit succeeded")
            receipts = workspace / "historical-receipts"
            receipts.mkdir(mode=0o700)
            denied_routes = verify_legacy_denials(
                route, access, main_native, b, receipts
            )
            oldroot = shared / next(
                row["work_dir"].split("/")[-1]
                for row in core.managed_status(workspace, cfg, "study", principal)[
                    "activities"
                ]
                if row.get("thread") == b["thread"]
            )
            assert oldroot.is_dir() and oldroot.stat().st_uid == os.geteuid()
            assert (
                subprocess.run(
                    ["/usr/bin/test", "-w", str(oldroot)],
                    user=uid,
                    group=uid,
                    extra_groups=[],
                ).returncode
                == 1
            )
            assigned = None
            if partner:
                assert studies.partners("study")[0]["individual"] == partner
                ab = studies.open(
                    "study",
                    1,
                    key(),
                    "Count synthetic samples with metric units.",
                    partner=partner,
                )
                target = (1, ab["thread"], ab["session"])
                aid = key()
                assert ab["assignment"]["state"] == "PREPARED"
                actual = studies.submit("study", *target, aid, request)
                assert actual["state"] == "ACCEPTED", actual
                assert (
                    await_result(studies, target, aid)["messages"] == result["messages"]
                )
                assigned = studies.attach("study", *target)["assignment"]
                assert assigned["state"] == "ACTIVE"
                assert assigned["runtime"] == actual["turn"]
                assert "Report the sample count only." in json.dumps(provider.calls[-1])

                # The actual native Turn is terminal. Withdraw membership before
                # offboarding; the transport closure still checks the archived
                # worker and exact frozen outcome under its narrow close grant.
                def change_membership(active, expected):
                    subject = dict(activation=1, thread=route["caller"])
                    with studies._member("study", subject) as (store, access):
                        store.membership(
                            access,
                            key(),
                            partner,
                            active,
                            expected,
                            "fixture membership change",
                        )

                change_membership(False, 1)
                hits = len(provider.calls)
                try:
                    studies.submit("study", *target, key(), request)
                except WorkbenchError:
                    pass
                else:
                    raise AssertionError("Offboarded member could still dispatch")
                assert len(provider.calls) == hits
                assert (
                    studies.retire("study", *target, key(), "Verified unit count.")[
                        "state"
                    ]
                    == "RETIRED"
                )
                change_membership(True, 2)
                unused = studies.open(
                    "study", 1, key(), "Unsent new partner study", partner=partner
                )
                unused_target = (1, unused["thread"], unused["session"])
                assert unused["assignment"]["state"] == "PREPARED"
                never = studies.retire(
                    "study", *unused_target, key(), "Retired before first turn."
                )
                assert never["state"] == "RETIRED", never
            assert len(provider.calls) == (
                4 if partner else 3
            ) and "PRIVATE-NONDISCLOSURE-SENTINEL" not in json.dumps(provider.calls)
            global_result = (
                verify_guest(studies, policy, route, provider) if global_owner else None
            )
            if exercise is not None:
                exercise(policy, workspace, route)
            return {
                "native": subprocess.check_output(
                    [binary, "--version"], text=True
                ).strip(),
                "binary_sha256": route["native_sha256"],
                "owner_sha256": route["profile_helper"]["sha256"],
                "main": main,
                "binding": b,
                "accepted": accepted,
                "result": result,
                "retired": closed,
                "provider": "credential-free loopback fixture",
                "provider_calls": len(provider.calls),
                "lost_ack": unknown,
                "recovered_turn": recovered["turn"],
                "main_states_during_sub_work": ["active", "notLoaded"],
                "main_resumes": 0,
                "affiliated_assignment": assigned,
                "global_guest": global_result,
                "withdrawn_partner_retirement_verified": bool(partner),
                "tools": [
                    t.get("name", t.get("type"))
                    for t in provider.calls[0].get("tools", [])
                ],
                "marker_released": False,
                "approved_profile_section_observed": True,
                "changed_source_dispatches": 0,
                "legacy_denials": denied_routes,
                "retired_work_root_writable": False,
                "peer_uid": uid,
                "broker_uid": os.geteuid(),
            }
    finally:
        if sp.poll() is None:
            os.killpg(sp.pid, signal.SIGTERM)
            try:
                sp.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(sp.pid, signal.SIGKILL)
                sp.wait(timeout=3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--helper", type=Path, required=True)
    parser.add_argument("--affiliations", type=Path)
    parser.add_argument("--global-owner", type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error(
            "The disposable fixture requires an isolated test broker capable of switching to uid 65534."
        )
    with tempfile.TemporaryDirectory(prefix="wb-managed-") as name, ThreadingHTTPServer(
        ("127.0.0.1", 0), Provider
    ) as server:
        server.calls = []
        server.waiting = threading.Event()
        server.release = threading.Event()
        th = threading.Thread(target=server.serve_forever)
        th.start()
        try:
            print(
                json.dumps(
                    run(
                        args.binary.resolve(),
                        args.helper.resolve(),
                        Path(name),
                        server,
                        args.affiliations and args.affiliations.resolve(),
                        global_owner=args.global_owner and args.global_owner.resolve(),
                    ),
                    indent=2,
                )
            )
        finally:
            server.shutdown()
            th.join()
