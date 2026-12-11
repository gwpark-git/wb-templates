"""Run a pinned installed wb-client against the actual Endpoint in the Sandbox."""
import hashlib
import json
from pathlib import Path
import unittest

from wb_client import Client, RemoteError
from wb_python import ArtifactAccess, Workbench, WorkbenchError
from wb_python.wire import encode_response
import test_endpoint as fixtures
from test_foundation import FakeNative, FakeProfiles


WIRE = "wb.python.remote.v1"
THREAD = "00000000-0000-4000-8000-000000000001"
TURN = "00000000-0000-4000-8000-000000000004"
CANONICAL = b'{"context":["shape=(2,3)"],"message":"Synthetic request","schema":"wb.python.v1"}'
GENERATED = ('{"schema":"wb.generated-result.v1","explanation":"Synthetic",'
             '"code":[{"id":"identity","language":"python","source":"def f(x):\\n    return x\\n"}],'
             '"dependencies":[],"validation":{"status":"not_run","evidence":[]}}')


class LocalWire:
    def __init__(self, endpoint):
        self.endpoint = endpoint
        self.calls = []

    def exchange(self, raw):
        packet = json.loads(raw)
        reply = self.endpoint.handle(raw)
        if reply["schema"] != WIRE or reply["id"] != packet["id"]:
            raise AssertionError("Endpoint diverged from independently specified v1 framing")
        self.calls.append((packet, reply))
        return encode_response(reply)


class Conformance(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.RestrictedEndpoint()
        self.fx.setUp()
        self.addCleanup(self.fx.tearDown)
        self.endpoint = self.fx.endpoint
        self.native = FakeNative()
        self.wb = Workbench(FakeProfiles(), allowed_threads=(THREAD,), caller_thread=fixtures.PARENT,
                            enabled_operations=("read", "resume", "submit", "start"),
                            receipt_log=self.endpoint._receipt_log(),
                            artifacts=ArtifactAccess(self.fx.root, self.endpoint.policy.artifacts),
                            _native=self.native)
        self.endpoint._workbench = self.wb
        self.wire = LocalWire(self.endpoint)
        self.client = Client(self.wire)

    def submit(self):
        session = self.client.attach("selected", THREAD)
        return session, session.submit("Synthetic request", context=["shape=(2,3)"])

    def complete(self, request):
        self.native.queued.clear()
        self.native.turn_rows = [{"id": TURN, "status": "completed"}]
        self.native.item_rows = [
            {"turnId": TURN, "item": {"type": "userMessage", "id": "native-user-item",
                                      "clientId": request.native["client_user_message_id"]}},
            {"turnId": TURN, "item": {"type": "agentMessage", "id": "native-answer-item",
                                      "phase": "final_answer", "text": GENERATED}},
        ]
        (self.fx.root / "owned.py").write_bytes(b"print('inert artifact')\n")

    def test_end_to_end_v1_identity_generated_and_artifact(self):
        self.assertEqual([p.name for p in self.client.profiles()], ["selected"])
        self.assertEqual(self.client.profile("selected").inspect(thread_id=THREAD)["record_state"], "PARKED")
        self.assertEqual([s.thread_id for s in self.client.sessions()], [THREAD])
        session, request = self.submit()
        submit, ack = self.wire.calls[-1]
        self.assertEqual(submit["arguments"]["request"], {"message": "Synthetic request", "context": ["shape=(2,3)"]})
        self.assertEqual(ack["result"]["request_sha256"], hashlib.sha256(CANONICAL).hexdigest())
        self.assertEqual(request.status()["state"], "queued")
        self.complete(request)
        resumed = session.resume()
        self.assertEqual((resumed.thread_id, resumed.session_id), (session.thread_id, session.session_id))
        reread = Client(LocalWire(self.endpoint)).request(request.handle)
        self.assertEqual(reread.events()["events"][0]["native"]["turn_id"], TURN)
        self.assertEqual(reread.generated()["provenance"]["native_item_id"], "native-answer-item")
        self.assertEqual(reread.artifact("selected-artifact").data, b"print('inert artifact')\n")
        self.assertEqual(reread.start().native["turn_id"], TURN)
        self.assertEqual([write[0] for write in self.native.writes], ["submit", "resume"])

    def test_unknown_turn_start_keeps_previous_queue_ack(self):
        _, request = self.submit()
        def lost_ack(*args):
            raise WorkbenchError("native_timeout", "Synthetic start acknowledgement loss", acceptance_unknown=True)
        self.native.start = lost_ack
        with self.assertRaises(RemoteError) as caught:
            request.start()
        self.assertTrue(caught.exception.acceptance_unknown)
        self.assertTrue(caught.exception.native_acknowledged)
        self.assertEqual(caught.exception.known_reference["queue_id"], "queue-1")
        self.assertEqual(caught.exception.request_handle, request.handle)

    def test_policy_independence_and_unrecognized_shape(self):
        denied = self.fx.make_endpoint({**self.fx.policy_data, "operations": []})
        with self.assertRaises(RemoteError) as caught:
            Client(LocalWire(denied)).profiles()
        self.assertEqual(caught.exception.code, "operation_not_authorized")
        def call(operation, arguments):
            raw = json.dumps({"schema": WIRE, "id": "fixed", "operation": operation, "arguments": arguments}).encode()
            return self.endpoint.handle(raw)["error"]["code"]
        self.assertEqual(call("request.cancel", {}), "unsupported_operation")
        self.assertEqual(call("profile.list", {"path": "/synthetic/private"}), "invalid_contract")
        self.assertEqual(call("request.status", {"request_handle": "f" * 64}), "request_not_authorized")
        self.assertEqual(self.native.writes, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
