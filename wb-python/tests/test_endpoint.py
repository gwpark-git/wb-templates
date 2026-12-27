"""Closed endpoint admission using owned files and synthetic authorities only."""
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from wb_python import RequestReference, SessionReference, WorkbenchError, build_request
from wb_python.endpoint import Endpoint, OperatorPolicy
from wb_python.wire import MAX_WIRE_REQUEST, MAX_WIRE_RESPONSE, REMOTE_SCHEMA

THREAD = "00000000-0000-4000-8000-000000000001"
PARENT = "00000000-0000-4000-8000-000000000002"
SESSION = "00000000-0000-4000-8000-000000000003"
TURN = "00000000-0000-4000-8000-000000000004"
CLIENT = "00000000-0000-4000-8000-000000000005"
FOREIGN = "00000000-0000-4000-8000-000000000006"
CWD = "/synthetic/workspace"


class Profiles:
    def __init__(self):
        self.calls = []

    def list_for(self, principal, threads):
        return self.list()

    def list(self):
        self.calls.append("list")
        return {"selected": {"entry": "private/owner.org"}, "foreign": {"entry": "secret/other.org"}}

    def recovery(self, profile, thread_id):
        self.calls.append(("recovery", profile, thread_id))
        return {"state": "READY", "profile": profile, "thread_id": thread_id,
                "record_state": "PARKED", "handoff_sha256": "a" * 64,
                "handoff_path": "private/HANDOFF.org", "confirmation": "private confirmation"}


class WorkbenchPeer:
    def __init__(self):
        self.calls = []
        self.body = "print('inert synthetic result')"
        self.raw = b"print('inert artifact')\n"
        self.receipts = None

    def attach(self, profile, thread_id, *, resume=False, expected_activation=None):
        assert expected_activation is None
        self.calls.append(("attach", profile, thread_id, resume))
        return SessionReference(profile, thread_id, SESSION, CWD)

    def submit(self, session, request):
        self.calls.append(("submit", request))
        ref = RequestReference(session, "native-queue-1", CLIENT, build_request(request).sha256)
        self.receipts.record(ref)
        return ref

    def status(self, reference):
        self.calls.append(("status", reference.queue_id))
        ref = reference.with_turn(TURN, correlation_item_id="native-user-item")
        return {"reference": ref.as_dict(), "state": "completed", "source": "native_snapshot",
                "thread_status": "notLoaded", "active_flags": [], "progress": None,
                "event_replay_supported": False}

    def events(self, reference):
        return [{"kind": "snapshot", **self.status(reference)},
                {"kind": "native_notification", "method": "turn/completed", "thread_id": THREAD, "turn_id": TURN}]

    def result(self, reference):
        return {**self.status(reference), "messages": [{"item_id": "native-answer-item", "text": self.body, "phase": "final_answer"}],
                "artifacts": [], "error": None, "code_execution": "inert_text_only"}

    def start(self, reference):
        self.calls.append(("start", reference.queue_id))
        return reference.with_turn(TURN)

    def artifact(self, reference, artifact_id):
        self.calls.append(("artifact", reference.queue_id, artifact_id))
        return self.raw

    def close(self):
        pass


class RestrictedEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wb-python-endpoint-synthetic-")
        self.root = Path(self.tmp.name)
        self.profiles = Profiles()
        self.peer = WorkbenchPeer()
        self.policy_data = {
            "schema": "wb.python.endpoint-policy.v1", "principal": "synthetic-a",
            "operations": ["profile.list", "profile.inspect", "session.list", "session.attach", "session.resume",
                           "request.submit", "request.start", "request.status", "request.events", "request.result", "request.artifact"],
            "profiles": ["selected"], "threads": {THREAD: "selected"}, "workspace": CWD,
            "profile_helper": {"path": "/operator/installed/helper.py", "sha256": "a" * 64},
            "native_socket": "/operator/existing/native.sock", "caller_thread": PARENT,
            "receipt_root": str(self.root),
            "artifacts": {"root": str(self.root), "registrations": [{
                "id": "selected-artifact", "thread_id": THREAD, "turn_id": TURN,
                "native_item_id": "native-answer-item", "relative_path": "owned.py", "media_type": "text/x-python",
                "bytes": len(self.peer.raw), "sha256": hashlib.sha256(self.peer.raw).hexdigest(),
            }]},
        }
        self.endpoint = self.make_endpoint()

    def tearDown(self):
        self.tmp.cleanup()

    def make_endpoint(self, policy=None):
        endpoint = Endpoint(OperatorPolicy.from_dict(policy or self.policy_data),
                            _profiles=self.profiles, _workbench=self.peer)
        self.peer.receipts = endpoint._receipt_log()
        return endpoint

    def call(self, op, args, *, endpoint=None, **extra):
        value = {"schema": REMOTE_SCHEMA, "id": "wire-1", "operation": op, "arguments": args, **extra}
        return (endpoint or self.endpoint).handle(json.dumps(value).encode())

    def submit(self, endpoint=None, **extra):
        result = self.call("request.submit", {"profile": "selected", "thread_id": THREAD,
                          "request": {"message": "Return inert synthetic code.", "context": ["Explicit shape=(2,3)"]}, **extra}, endpoint=endpoint)
        self.assertNotIn("error", result)
        return result["result"]

    def assert_error(self, code, value):
        self.assertEqual(value["error"]["code"], code)
        self.assertNotIn("result", value)

    def test_filtered_profile_metadata_never_discloses_unselected_records_or_paths(self):
        result = self.call("profile.list", {})["result"]
        self.assertEqual(result, {"profiles": [{"profile": "selected"}]})
        inspected = self.call("profile.inspect", {"profile": "selected", "thread_id": THREAD})["result"]
        self.assertEqual(inspected["record_state"], "PARKED")
        self.assertNotIn("private/", json.dumps(inspected))
        self.assertNotIn("confirmation", json.dumps(inspected))
        before = list(self.profiles.calls)
        self.assert_error("profile_not_authorized", self.call("profile.inspect", {"profile": "foreign"}))
        self.assert_error("thread_not_authorized", self.call("profile.inspect", {"profile": "selected", "thread_id": FOREIGN}))
        self.assertEqual(before, self.profiles.calls)

    def test_payload_cannot_select_principal_policy_config_or_arbitrary_operations(self):
        for field in ("principal", "policy", "config", "path", "command", "approvalPolicy"):
            self.assert_error("invalid_contract", self.call("profile.list", {}, **{field: "forbidden"}))
        for op in ("shell", "python", "fs/readFile", "raw_rpc", "session.create"):
            reply = self.call(op, {})
            self.assert_error("unsupported_operation", reply)
            self.assertEqual(reply["id"], "wire-1")
        self.assertEqual(self.profiles.calls, [])
        self.assertEqual(self.peer.calls, [])

    def test_wire_version_duplicate_fields_size_and_nonfinite_data_refuse(self):
        self.assert_error("invalid_json", self.endpoint.handle(
            b'{"schema":"wb.python.remote.v1","id":"wire-1","operation":"profile.list","arguments":{"limit":1e999}}'))
        self.assert_error("unsupported_schema", self.call("profile.list", {}, schema="other"))
        self.assert_error("request_too_large", self.endpoint.handle(b" " * (MAX_WIRE_REQUEST + 1)))
        raw = b'{"schema":"wb.python.remote.v1","id":"a","id":"b","operation":"profile.list","arguments":{}}'
        self.assert_error("invalid_json", self.endpoint.handle(raw))
        self.assert_error("invalid_json", self.endpoint.handle(b'{"x": NaN}'))
        self.assert_error("invalid_json", self.endpoint.handle(json.dumps({"schema": REMOTE_SCHEMA, "id": "x", "operation": "profile.list", "arguments": {}}).encode("utf-16")))
        self.assertEqual(self.peer.calls, [])

    def test_operation_thread_and_explicit_resume_policy_apply_before_native_access(self):
        data = {**self.policy_data, "operations": ["request.submit", "session.attach"]}
        restricted = self.make_endpoint(data)
        self.assert_error("operation_not_authorized", self.call("request.result", {"request_handle": "a" * 64}, endpoint=restricted))
        self.assert_error("operation_not_authorized", self.call("request.submit", {
            "profile": "selected", "thread_id": THREAD, "request": {"message": "x"}, "resume": True}, endpoint=restricted))
        self.assert_error("thread_not_authorized", self.call("session.attach", {"profile": "selected", "thread_id": FOREIGN}))
        self.assertEqual(self.peer.calls, [])
        self.submit(resume=True)
        self.assertEqual(self.peer.calls[0], ("attach", "selected", THREAD, True))

    def test_submit_returns_distinct_stable_handle_and_never_requires_immediate_start(self):
        submitted = self.submit()
        handle = submitted["request_handle"]
        self.assertEqual(len(handle), 64)
        self.assertNotEqual(handle, submitted["native"]["queued_submission_id"])
        self.assertEqual(submitted["acceptance"], "native_acknowledged")
        self.assertNotIn("state", submitted)
        self.assertIsNone(submitted["native"]["turn_id"])
        self.assertEqual([call[0] for call in self.peer.calls], ["attach", "submit"])
        # Another endpoint instance/process configuration uses the same namespace
        # and original immutable queue-only handle after native auto-consumption.
        other = self.make_endpoint()
        status = self.call("request.status", {"request_handle": handle}, endpoint=other)["result"]
        self.assertEqual(status["request_handle"], handle)
        self.assertEqual(status["native"]["turn_id"], TURN)
        self.assertEqual(status["state"], "completed")
        self.assertNotIn("cwd", json.dumps(status))

    def test_every_request_read_or_start_rechecks_principal_namespace_and_scope(self):
        handle = self.submit()["request_handle"]
        foreign_principal = self.make_endpoint({**self.policy_data, "principal": "synthetic-b"})
        changed_scope = self.make_endpoint({**self.policy_data, "threads": {FOREIGN: "selected"}, "artifacts": {"root": str(self.root), "registrations": []}})
        for operation in ("request.status", "request.events", "request.result", "request.start", "request.artifact"):
            args = {"request_handle": handle, **({"artifact_id": "selected-artifact"} if operation == "request.artifact" else {})}
            before = list(self.peer.calls)
            self.assert_error("request_not_authorized", self.call(operation, args, endpoint=foreign_principal))
            self.assert_error("thread_not_authorized", self.call(operation, args, endpoint=changed_scope))
            self.assertEqual(before, self.peer.calls)
        self.assert_error("invalid_identifier", self.call("request.status", {"request_handle": "../../other"}))
        self.assert_error("invalid_identifier", self.call("request.status", {"request_handle": TURN}))

    def test_closed_context_fields_and_request_reference_overrides_refuse(self):
        for key in ("files", "variables", "environment", "history", "kernel", "notebook", "path", "model", "sandbox"):
            reply = self.call("request.submit", {"profile": "selected", "thread_id": THREAD,
                              "request": {"message": "x", key: "forbidden"}})
            self.assert_error("invalid_contract", reply)
        self.assert_error("invalid_text", self.call("request.submit", {"profile": "selected", "thread_id": THREAD,
                          "request": {"message": "x" * 32769}}))
        self.assert_error("invalid_contract", self.call("request.result", {"request_handle": "a" * 64, "reference": {"thread_id": FOREIGN}}))
        self.assertEqual(self.peer.calls, [])

    def test_result_event_and_artifact_are_bounded_inert_data(self):
        handle = self.submit()["request_handle"]
        sentinel = self.root / "never-executed"
        self.peer.body = "open(" + repr(str(sentinel)) + ", 'w').write('bad')"
        result = self.call("request.result", {"request_handle": handle})["result"]
        self.assertEqual(result["request_handle"], handle)
        self.assertEqual(result["code_execution"], "inert_text_only")
        self.assertFalse(sentinel.exists())
        events = self.call("request.events", {"request_handle": handle})["result"]
        self.assertEqual(events["events"][0]["native"]["turn_id"], TURN)
        self.assertFalse(events["event_replay_supported"])
        artifact = self.call("request.artifact", {"request_handle": handle, "artifact_id": "selected-artifact"})["result"]
        self.assertEqual(base64.b64decode(artifact["data"]), self.peer.raw)
        before = list(self.peer.calls)
        self.assert_error("artifact_not_authorized", self.call("request.artifact", {"request_handle": handle, "artifact_id": "foreign-artifact"}))
        self.assert_error("invalid_identifier", self.call("request.artifact", {"request_handle": handle, "artifact_id": "../owned.py"}))
        self.assertEqual(before, self.peer.calls)
        self.peer.body = "x" * MAX_WIRE_RESPONSE
        self.assert_error("result_too_large", self.call("request.result", {"request_handle": handle}))

    def test_lost_ack_reference_retains_ids_without_private_configuration(self):
        def lost(*_):
            error = WorkbenchError("acceptance_unknown", "Native acknowledgement unavailable; no retry.", acceptance_unknown=True)
            error.reference = {"thread_id": THREAD, "client_message_id": CLIENT, "request_sha256": "b" * 64,
                               "cwd": "/private/path", "environment": "secret"}
            raise error
        self.peer.submit = lost
        reply = self.call("request.submit", {"profile": "selected", "thread_id": THREAD, "request": {"message": "x"}})
        self.assert_error("acceptance_unknown", reply)
        self.assertEqual(reply["error"]["known_native_reference"]["client_message_id"], CLIENT)
        self.assertNotIn("private/path", json.dumps(reply))
        self.assertNotIn("secret", json.dumps(reply))
        self.assertEqual([c[0] for c in self.peer.calls], ["attach"])

    def test_no_duplicate_post_ack_receipt_write_and_serialization_fault_keeps_ids(self):
        original = self.peer.receipts.record
        with patch.object(self.peer.receipts, "record", wraps=original) as recorded:
            accepted = self.submit()
            self.assertEqual(recorded.call_count, 1)
        def oversized(_):
            raise WorkbenchError("result_too_large", "Synthetic post-ack serialization failure.")
        with patch("wb_python.endpoint.encode_response", side_effect=oversized):
            reply = self.call("request.submit", {"profile": "selected", "thread_id": THREAD, "request": {"message": "x"}})
        self.assert_error("result_too_large", reply)
        self.assertTrue(reply["error"]["native_acknowledged"])
        self.assertEqual(reply["error"]["known_native_reference"]["queue_id"], "native-queue-1")
        self.assertFalse(reply["error"]["acceptance_unknown"])
        self.assertEqual(len(reply["error"]["request_handle"]), 64)
        self.assertEqual(len(accepted["request_handle"]), 64)

    def test_native_ack_receipt_fsync_failure_retains_known_ids_without_publishing_durability(self):
        with patch("wb_python.receipts.os.fsync", side_effect=OSError("synthetic disk fault")):
            reply = self.call("request.submit", {"profile": "selected", "thread_id": THREAD, "request": {"message": "x"}})
        self.assert_error("receipt_write_failed", reply)
        self.assertTrue(reply["error"]["native_acknowledged"])
        self.assertEqual(reply["error"]["known_native_reference"]["queue_id"], "native-queue-1")
        self.assertNotIn("request_handle", reply["error"])
        self.assertEqual([c[0] for c in self.peer.calls], ["attach", "submit"])

    def test_unexpected_failure_during_native_write_is_unknown_and_not_replayed(self):
        writes = []
        def uncertain(*_):
            writes.append("one attempt")
            raise OSError("private implementation path")
        self.peer.submit = uncertain
        reply = self.call("request.submit", {"profile": "selected", "thread_id": THREAD, "request": {"message": "x"}})
        self.assert_error("endpoint_failure", reply)
        self.assertTrue(reply["error"]["acceptance_unknown"])
        self.assertNotIn("private implementation path", json.dumps(reply))
        self.assertEqual(writes, ["one attempt"])

    def test_private_deployment_policy_load_and_invalid_policy(self):
        path = self.root / "policy.json"
        path.write_text(json.dumps(self.policy_data))
        os.chmod(path, 0o600)
        self.assertEqual(OperatorPolicy.load(path).principal, "synthetic-a")
        os.chmod(path, 0o644)
        with self.assertRaises(WorkbenchError):
            OperatorPolicy.load(path)
        for mutation in ({"operations": ["raw_rpc"]}, {"threads": {THREAD: "foreign"}}, {"principal": "../other"}):
            with self.assertRaises(WorkbenchError):
                OperatorPolicy.from_dict({**self.policy_data, **mutation})


if __name__ == "__main__":
    unittest.main()
