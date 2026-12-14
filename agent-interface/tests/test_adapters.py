"""Generic contract tests use an unrelated package, not scientific kernels."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from mock_adapter import MockScaleAdapter, InvalidOutputAdapter
from wb_interactive import LocalClient, ProtocolError


class RegisteredAdapterBehavior(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.resource = self.base / "private-resource"
        self.resource.mkdir()
        self.path = self.resource / "value.json"
        self.path.write_text('{"value": 3}\n')
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.resources = {"approved": {"kind": "mock-scalar", "root": str(self.resource),
                                       "files": ["value.json"], "sha256": {"value.json": self.digest}}}
        self.client = LocalClient(self.base / "tasks", allowed_operations=("mock_scale",),
                                  adapters=(MockScaleAdapter,), resources=self.resources)

    def task(self):
        return {"operation": "mock_scale", "parameters": {"factor": 2},
                "inputs": {"resources": {"baseline": "approved"}},
                "policy": {"execution": "sandbox", "data_access": "registered-read-only"}}

    def terminal(self, client, task_id):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if client.status(task_id)["state"] in ("succeeded", "failed", "cancelled"):
                result = client.result(task_id)
                process = client._processes.get(task_id)
                if process is not None:
                    process.wait(timeout=5)
                    client.status(task_id)
                return result
            time.sleep(0.01)
        client.cancel(task_id)
        self.fail("Bounded adapter task did not complete.")

    def test_discovery_dispatch_native_result_provenance_and_unchanged_resource(self):
        capability = next(x for x in self.client.capabilities() if x["operation"] == "mock_scale")
        self.assertEqual(capability["status"], "available")
        self.assertNotIn(str(self.resource), json.dumps(self.client.capabilities()))
        result = self.terminal(self.client, self.client.submit(self.task()))
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["result"]["scaled"], 6)
        self.assertEqual(result["provenance"]["adapter_result_kind"], "mock-scaled-scalar.v1")
        self.assertEqual(result["provenance"]["resource_sha256"]["approved:value.json"]["sha256"], self.digest)
        self.assertNotIn(str(self.resource), json.dumps(result))
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)
        self.assertEqual(json.loads(self.client.artifact(result["task_id"], "scaled_result"))["scaled"], 6)

    def test_missing_resource_kind_or_disabled_adapter_cannot_submit(self):
        unconfigured = LocalClient(self.base / "unconfigured", allowed_operations=("mock_scale",),
                                    adapters=(MockScaleAdapter,))
        self.assertEqual(next(x for x in unconfigured.capabilities() if x["operation"] == "mock_scale")["status"], "unconfigured")
        with self.assertRaises(ProtocolError):
            unconfigured.submit(self.task())
        denied = LocalClient(self.base / "denied", adapters=(MockScaleAdapter,), resources=self.resources)
        self.assertEqual(next(x for x in denied.capabilities() if x["operation"] == "mock_scale")["status"], "disabled")
        with self.assertRaises(ProtocolError):
            denied.submit(self.task())

    def test_task_cannot_choose_import_path_resource_member_or_invalid_parameter(self):
        mutations = [
            {"module": "os", "command": "touch sentinel"},
            {"parameters": {"factor": 101}},
            {"parameters": {"factor": 2, "path": "/private"}},
            {"inputs": {"resources": {"baseline": "../escape"}}},
            {"inputs": {"resources": {"baseline": "approved"}, "files": ["secret"]}},
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(ProtocolError):
                self.client.submit({**self.task(), **mutation})

    def test_changed_resource_hash_produces_failure_without_raw_data(self):
        self.path.write_text('{"value": 9000}\n')
        result = self.terminal(self.client, self.client.submit(self.task()))
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["error"]["code"], "resource_integrity_error")
        self.assertNotIn("9000", json.dumps(result))

    def test_fifo_resource_is_rejected_without_blocking_worker(self):
        self.path.unlink()
        os.mkfifo(self.path)
        result = self.terminal(self.client, self.client.submit(self.task()))
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["error"]["code"], "unsafe_path")

    def test_enum_integer_choice_does_not_accept_json_boolean(self):
        manifest = {**InvalidOutputAdapter.manifest,
                    "parameters": {"fault": {"type": "enum", "values": [1]}}}
        with mock.patch.object(InvalidOutputAdapter, "manifest", manifest):
            client = LocalClient(self.base / "enum", allowed_operations=("invalid_output",),
                                 adapters=(InvalidOutputAdapter,))
            with self.assertRaises(ProtocolError):
                client.submit({"operation": "invalid_output", "parameters": {"fault": True},
                               "inputs": {"resources": {}},
                               "policy": {"execution": "sandbox", "data_access": "registered-read-only"}})

    def test_invalid_adapter_payload_is_rejected_before_artifact_writes(self):
        client = LocalClient(self.base / "faults", allowed_operations=("invalid_output",),
                             adapters=(InvalidOutputAdapter,))
        for fault in ("duplicate", "oversize", "nonfinite"):
            task_id = client.submit({"operation": "invalid_output", "parameters": {"fault": fault},
                                      "inputs": {"resources": {}},
                                      "policy": {"execution": "sandbox", "data_access": "registered-read-only"}})
            result = self.terminal(client, task_id)
            self.assertEqual(result["state"], "failed")
            self.assertEqual(result["error"]["code"], "invalid_adapter_output")
            self.assertFalse(list((client.root / task_id).glob("artifact-*")))


if __name__ == "__main__":
    unittest.main()
