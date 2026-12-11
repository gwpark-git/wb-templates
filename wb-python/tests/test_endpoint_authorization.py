"""Direct endpoint tests bypassing Host Client; authorities below RPC are real.

Native queue/history and Profile selection are synthetic. These tests do not
prove SSH account restrictions, live approvals or Host mount isolation.
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from wb_python import ArtifactAccess, RequestReference, Workbench
from wb_python.endpoint import OperatorPolicy
import test_endpoint as endpoint_fixtures
from test_endpoint import THREAD, PARENT, TURN, CLIENT, FOREIGN
from test_foundation import FakeNative, FakeProfiles


class EndpointAuthorityRegressions(unittest.TestCase):
    def setUp(self):
        self.fixture = endpoint_fixtures.RestrictedEndpoint()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.endpoint = self.fixture.endpoint
        self.native = FakeNative()
        policy = self.endpoint.policy
        self.wb = Workbench(FakeProfiles(), allowed_threads=(THREAD,), caller_thread=PARENT,
                            enabled_operations=("read", "submit", "resume", "start"),
                            receipt_log=self.endpoint._receipt_log(),
                            artifacts=ArtifactAccess(self.fixture.root, policy.artifacts), _native=self.native)
        self.endpoint._workbench = self.wb
        session = self.wb.attach("selected", THREAD)
        self.ref = RequestReference(session, "queue-1", CLIENT, "a" * 64).with_turn(TURN)
        self.handle = self.wb.receipts.record(self.ref)
        self.native.turn_rows = [{"id": TURN, "status": "completed"}, {"id": FOREIGN, "status": "completed"}]
        self.native.item_rows = [{"turnId": TURN, "item": {"type": "agentMessage", "id": "native-answer-item", "text": "inert"}}]
        self.native.items = lambda thread, turn, cursor=None: {
            "data": [r for r in self.native.item_rows if turn is None or r["turnId"] == turn], "nextCursor": None}
        (self.fixture.root / "owned.py").write_bytes(self.fixture.peer.raw)

    def call(self, op, args):
        return self.fixture.call(op, args, endpoint=self.endpoint)

    def test_cross_request_turn_and_unobserved_item_refuse_before_file_read(self):
        from wb_python import artifacts
        with patch.object(artifacts, "read_regular", wraps=artifacts.read_regular) as read:
            other_ref = RequestReference(self.ref.session, "other-queue", FOREIGN, "b" * 64).with_turn(FOREIGN)
            other = self.wb.receipts.record(other_ref)
            reply = self.call("request.artifact", {"request_handle": other, "artifact_id": "selected-artifact"})
            self.fixture.assert_error("artifact_not_authorized", reply)
            self.native.item_rows[0]["item"]["id"] = "not-the-registered-item"
            reply = self.call("request.artifact", {"request_handle": self.handle, "artifact_id": "selected-artifact"})
            self.fixture.assert_error("artifact_not_authorized", reply)
            read.assert_not_called()

    def test_valid_artifact_then_tamper_is_detected_by_backing_authority(self):
        args = {"request_handle": self.handle, "artifact_id": "selected-artifact"}
        result = self.call("request.artifact", args)
        self.assertNotIn("error", result)
        (self.fixture.root / "owned.py").write_bytes(b"tampered")
        self.fixture.assert_error("artifact_integrity_error", self.call("request.artifact", args))

    def test_direct_schema_and_policy_refusals_do_not_reach_native(self):
        with patch.object(self.native, "read_thread", wraps=self.native.read_thread) as read:
            for op, args in (("session.attach", {"profile": "selected", "thread_id": THREAD, "command": "bad"}),
                             ("session.resume", {"profile": "selected", "thread_id": FOREIGN}),
                             ("request.result", {"request_handle": self.handle, "path": "/private"}),
                             ("request.artifact", {"request_handle": self.handle, "artifact_id": "../owned.py"})):
                with self.subTest(op=op):
                    self.assertIn("error", self.call(op, args))
            self.endpoint.policy = OperatorPolicy.from_dict({**self.fixture.policy_data, "operations": ["request.status"]})
            for op, args in (("session.resume", {"profile": "selected", "thread_id": THREAD}),
                             ("request.submit", {"profile": "selected", "thread_id": THREAD, "request": {"message": "x"}}),
                             ("request.start", {"request_handle": self.handle})):
                self.fixture.assert_error("operation_not_authorized", self.call(op, args))
            read.assert_not_called()
            self.assertEqual(self.native.writes, [])

    def test_real_stdio_process_rejects_bypass_payloads_without_native_connection(self):
        policy = self.fixture.root / "deny-policy.json"
        policy.write_text(json.dumps({**self.fixture.policy_data, "operations": []}))
        policy.chmod(0o600)
        source = str(Path(__file__).resolve().parents[1])
        env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": source, "PYTHONDONTWRITEBYTECODE": "1"}
        for operation, arguments in (("shell", {}), ("request.submit", {"command": "bad"}),
                                     ("profile.list", {"extra": "bad"})):
            raw = json.dumps({"schema": "wb.python.remote.v1", "id": "probe", "operation": operation, "arguments": arguments}).encode()
            result = subprocess.run([sys.executable, "-B", "-c",
                                     "from wb_python.endpoint import main; raise SystemExit(main())", "--policy", str(policy)],
                                    input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=5)
            self.assertEqual(result.returncode, 3)
            self.assertEqual(result.stderr, b"")
            self.assertIn(json.loads(result.stdout)["error"]["code"], {"unsupported_operation", "operation_not_authorized"})
        self.assertEqual(self.native.writes, [])


if __name__ == "__main__":
    unittest.main()
