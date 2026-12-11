"""Real local endpoint framing/admission and owned serialization, no native I/O."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from wb_python import LocalTransport, WorkbenchError
from wb_python.endpoint import Endpoint, OperatorPolicy


def policy(root):
    return OperatorPolicy.from_dict({
        "schema": "wb.python.endpoint-policy.v1", "principal": "synthetic",
        "operations": ["profile.list"], "profiles": ["chosen"], "threads": {},
        "workspace": "/synthetic/workspace", "profile_helper": {
            "path": "/synthetic/helper.py", "sha256": "a" * 64},
        "native_socket": "/synthetic/native.sock",
        "caller_thread": "00000000-0000-4000-8000-000000000001", "receipt_root": str(root)})


class Profiles:
    def list_for(self, principal, threads):
        return self.list()

    def list(self):
        return {"chosen": {"private": "not-forwarded"}, "foreign": {}}


class LocalEndpoint(unittest.TestCase):
    def test_real_wire_filter_admission_bounds_and_no_process_or_socket(self):
        with tempfile.TemporaryDirectory(prefix="wb-local-") as root:
            def endpoint(selected, **options):
                return Endpoint(selected, _profiles=Profiles(), **options)
            with patch("wb_python.local.Endpoint", side_effect=endpoint), \
                    patch("subprocess.Popen", side_effect=AssertionError("no child")), \
                    patch("socket.socket", side_effect=AssertionError("no connection")):
                with LocalTransport(policy(Path(root))) as transport:
                    packet = {"schema": "wb.python.remote.v1", "id": "selected-call",
                              "operation": "profile.list", "arguments": {}}
                    raw = transport.exchange(json.dumps(packet).encode())
                    self.assertIs(type(raw), bytes)
                    self.assertEqual(json.loads(raw), {"schema": "wb.python.remote.v1", "id": "selected-call",
                                                       "result": {"profiles": [{"profile": "chosen"}]}})
                    packet["operation"] = "session.list"
                    self.assertEqual(json.loads(transport.exchange(json.dumps(packet).encode()))["error"]["code"],
                                     "operation_not_authorized")
                    self.assertEqual(json.loads(transport.exchange(b"x" * 65_537))["error"]["code"], "request_too_large")

    def test_branch_opt_in_requires_file_backed_operator_policy(self):
        with self.assertRaises(WorkbenchError) as caught:
            LocalTransport(policy(Path("/synthetic/receipts")), branch_research=True)
        self.assertEqual(caught.exception.code, "invalid_policy")

    def test_two_exchanges_and_close_cannot_overlap_endpoint_scratch(self):
        entered, release, second = threading.Event(), threading.Event(), threading.Event()
        observations = []

        class BlockingEndpoint:
            def handle(self, raw):
                observations.append(raw)
                if raw == b"first":
                    entered.set()
                    if not release.wait(2):
                        raise AssertionError("test release deadline")
                else:
                    second.set()
                return {"response": raw.decode()}

            def close(self):
                observations.append("closed")

        endpoint = BlockingEndpoint()
        failures = []
        def exchange(raw):
            try:
                transport.exchange(raw)
            except BaseException as error:
                failures.append(error)
        with patch("wb_python.local.Endpoint", return_value=endpoint):
            transport = LocalTransport(policy(Path("/synthetic/receipts")))
            first = threading.Thread(target=exchange, args=(b"first",))
            following = threading.Thread(target=exchange, args=(b"second",))
            first.start()
            try:
                self.assertTrue(entered.wait(1))
                following.start()
                self.assertFalse(second.wait(0.05))
            finally:
                release.set()
                first.join(2)
                if following.ident is not None:
                    following.join(2)
            self.assertFalse(first.is_alive())
            self.assertFalse(following.is_alive())
            self.assertEqual(failures, [])
            self.assertEqual(observations, [b"first", b"second"])
            transport.close()
            transport.close()
            self.assertEqual(observations.count("closed"), 1)
            with self.assertRaises(WorkbenchError) as caught:
                transport.exchange(b"third")
            self.assertEqual(caught.exception.code, "transport_closed")
            self.assertEqual(observations, [b"first", b"second", "closed"])

    def test_context_exception_closes_and_invalid_policy_never_connects(self):
        with tempfile.TemporaryDirectory(prefix="wb-local-") as root:
            endpoint = Endpoint(policy(Path(root)), _profiles=Profiles())
            with patch.object(endpoint, "close", wraps=endpoint.close) as closed, \
                    patch("wb_python.local.Endpoint", return_value=endpoint):
                with self.assertRaisesRegex(RuntimeError, "caller failure"):
                    with LocalTransport(endpoint.policy) as transport:
                        with self.assertRaises(WorkbenchError):
                            transport.exchange("not bytes")
                        raise RuntimeError("caller failure")
                closed.assert_called_once()
                with self.assertRaises(WorkbenchError):
                    transport.__enter__()
        with self.assertRaises(WorkbenchError):
            LocalTransport("request-controlled-policy")


class InflightClose(unittest.TestCase):
    def test_close_waits_for_owned_inflight_exchange_then_refuses_later_calls(self):
        entered, release, closing, closed = (threading.Event() for _ in range(4))
        observed, failures = [], []
        class EndpointPeer:
            def handle(self, _):
                entered.set()
                if not release.wait(2):
                    raise AssertionError("test release deadline")
                observed.append("exchange")
                return {"ok": True}

            def close(self):
                observed.append("close")
                closed.set()

        with patch("wb_python.local.Endpoint", return_value=EndpointPeer()):
            transport = LocalTransport(policy(Path("/synthetic/receipts")))
        def exchange():
            try:
                transport.exchange(b"selected")
            except BaseException as error:
                failures.append(error)
        def close():
            closing.set()
            transport.close()
        request, closer = threading.Thread(target=exchange), threading.Thread(target=close)
        request.start()
        try:
            self.assertTrue(entered.wait(1))
            closer.start()
            self.assertTrue(closing.wait(1))
            self.assertFalse(closed.wait(0.05))
        finally:
            release.set()
            request.join(2)
            if closer.ident is not None:
                closer.join(2)
        self.assertEqual(failures, [])
        self.assertFalse(request.is_alive())
        self.assertFalse(closer.is_alive())
        self.assertEqual(observed, ["exchange", "close"])
        with self.assertRaises(WorkbenchError):
            transport.exchange(b"late")


if __name__ == "__main__":
    unittest.main()
