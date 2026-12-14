"""Behavioral lifecycle, numerical oracle, recipe and storage-boundary checks."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from wb_interactive import LocalClient, ProtocolError, apply_plot_recipe, validate_plot_recipe


def numeric(**parameters):
    return {"operation": "integrate_decay",
            "parameters": {"rate": 1.25, "upper": 4.0, "steps": 10_000, **parameters},
            "policy": {"execution": "sandbox", "data_access": "synthetic"}}


def recipe_task():
    return {"operation": "plot_recipe",
            "inputs": {"dataset_id": "local-curve", "columns": ["time", "response"]},
            "parameters": {"x": "time", "y": "response", "color_mode": "color"},
            "policy": {"execution": "generate-only", "data_access": "metadata-only"}}


class InterfaceBehavior(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "tasks"
        self.client = LocalClient(self.root, allowed_operations=("integrate_decay", "plot_recipe"))
        self.addCleanup(self.finish_workers)

    def finish_workers(self):
        for task_id, process in list(self.client._processes.items()):
            if process.poll() is None:
                self.client.cancel(task_id)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)

    def terminal(self, task_id):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = self.client.status(task_id)
            if status["state"] in ("succeeded", "cancelled", "failed"):
                return self.client.result(task_id)
            time.sleep(0.01)
        self.fail("Owned task did not finish within the bounded test timeout.")

    def assert_protocol(self, code, call):
        with self.assertRaises(ProtocolError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(set(caught.exception.as_dict()), {"code", "message"})

    def test_real_worker_numeric_oracle_artifacts_and_reconnect(self):
        task_id = self.client.submit(numeric())
        self.assertIn(self.client.status(task_id)["state"], ("queued", "running", "succeeded"))
        output = self.terminal(task_id)
        self.assertEqual(output["state"], "succeeded")
        actual = output["result"]["integral"]
        expected = -math.expm1(-5.0) / 1.25
        self.assertLess(abs(actual - expected), 2e-8)
        self.assertEqual(len(output["result"]["series"]["x"]), 101)
        reconnected = LocalClient(self.root, allowed_operations=("integrate_decay",))
        self.assertEqual(reconnected.result(task_id), output)
        data = reconnected.artifact(task_id, "numerical_result")
        descriptor = next(a for a in output["artifacts"] if a["id"] == "numerical_result")
        self.assertEqual(hashlib.sha256(data).hexdigest(), descriptor["sha256"])
        self.assertEqual(json.loads(data)["integral"], actual)
        self.assertFalse(output["provenance"]["generated_code_executed"])
        self.assertEqual(output["provenance"]["parameters"]["steps"], 10_000)
        self.assertTrue(output["provenance"]["source_sha256"])
        self.assertEqual([e["event"] for e in output["logs"]],
                         ["task_submitted", "worker_launch_requested", "worker_started", "task_succeeded"])
        self.assertEqual(self.client.cancel(task_id)["state"], "succeeded")

    def test_constant_model_and_deterministic_scientific_result(self):
        first = self.terminal(self.client.submit(numeric(rate=0, upper=3)))
        second = self.terminal(self.client.submit(numeric(rate=0, upper=3)))
        self.assertEqual(first["result"], second["result"])
        self.assertAlmostEqual(first["result"]["integral"], 3, places=14)
        self.assertLess(first["result"]["absolute_error"], 1e-14)

    def test_operator_capability_default_denies_before_task_creation(self):
        denied = LocalClient(self.root)
        before = list(self.root.iterdir())
        self.assert_protocol("permission_denied", lambda: denied.submit(numeric()))
        self.assertEqual(list(self.root.iterdir()), before)

    def test_invalid_requests_never_create_a_task(self):
        invalid = []
        for mutation in (
            {"operation": "shell"}, {"command": "touch sentinel"},
            {"parameters": {"rate": 1, "upper": 4, "steps": 10_000_001}},
            {"parameters": {"rate": float("nan"), "upper": 4, "steps": 2}},
            {"policy": {"execution": "host", "data_access": "private"}},
            {"inputs": {"path": "/private/data.csv"}},
        ):
            invalid.append({**numeric(), **mutation})
        for mutation in (
            {"inputs": {"dataset_id": "local-curve", "columns": ["time", "response"], "rows": [1, 2]}},
            {"inputs": {"dataset_id": "https://example.test/private", "columns": ["time"]}},
            {"inputs": {"dataset_id": "local-curve", "columns": [{"raw": [1]}]}},
            {"parameters": {"x": "time", "y": "secret", "color_mode": "color"}},
            {"parameters": {"x": "time", "y": "response", "color_mode": "park-2026"}},
        ):
            invalid.append({**recipe_task(), **mutation})
        for spec in invalid:
            with self.subTest(spec=spec):
                before = list(self.root.iterdir())
                with self.assertRaises(ProtocolError):
                    self.client.submit(spec)
                self.assertEqual(list(self.root.iterdir()), before)

    def test_queued_cancel_and_result_not_ready(self):
        self.client = LocalClient(self.root, allowed_operations=("integrate_decay",), start_workers=False)
        task_id = self.client.submit(numeric())
        self.assertEqual(self.client.status(task_id)["state"], "queued")
        self.assert_protocol("not_ready", lambda: self.client.result(task_id))
        self.assertEqual(self.client.cancel(task_id)["state"], "cancelled")
        self.assertEqual(self.client.result(task_id)["artifacts"], [])
        self.assert_protocol("invalid_state", lambda: self.client.start(task_id))

    def test_operator_worker_capacity_is_enforced_across_clients(self):
        self.client = LocalClient(self.root, allowed_operations=("integrate_decay",), max_workers=1)
        task_id = self.client.submit(numeric(steps=10_000_000))
        another = LocalClient(self.root, allowed_operations=("integrate_decay",), max_workers=1)
        self.assert_protocol("capacity_exceeded", lambda: another.submit(numeric()))
        self.client.cancel(task_id)
        self.assertEqual(self.terminal(task_id)["state"], "cancelled")

    def test_real_running_worker_cancel_has_no_later_success(self):
        task_id = self.client.submit(numeric(steps=10_000_000))
        process = self.client._processes[task_id]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and self.client.status(task_id)["state"] != "running":
            time.sleep(0.005)
        self.assertEqual(self.client.status(task_id)["state"], "running")
        self.assertEqual(self.client.cancel(task_id)["state"], "cancelling")
        output = self.terminal(task_id)
        process.wait(timeout=5)
        self.assertEqual(output["state"], "cancelled")
        self.assertEqual(output["artifacts"], [])
        self.assertEqual(self.client.status(task_id)["state"], "cancelled")
        self.assertFalse((self.root / task_id / "result.json").exists())

    def test_real_worker_reports_corrupted_request_as_failure(self):
        self.client = LocalClient(self.root, allowed_operations=("integrate_decay",), start_workers=False)
        task_id = self.client.submit(numeric())
        path = self.root / task_id / "request.json"
        changed = json.loads(path.read_text())
        changed["parameters"]["rate"] = 2
        path.write_text(json.dumps(changed))
        self.client.start(task_id)
        output = self.terminal(task_id)
        self.assertEqual(output["state"], "failed")
        self.assertEqual(output["error"]["code"], "request_integrity_error")
        self.assertNotIn(str(self.root), json.dumps(output))

    def test_launch_failure_is_structured_without_raw_exception_or_credentials(self):
        with mock.patch("wb_interactive.client.subprocess.Popen", side_effect=OSError("PRIVATE_TOKEN=never-log")):
            output = self.client.result(self.client.submit(numeric()))
        self.assertEqual(output["state"], "failed")
        self.assertEqual(output["error"]["code"], "worker_launch_failed")
        self.assertNotIn("PRIVATE_TOKEN", json.dumps(output))

    def test_metadata_recipe_and_explicit_approved_in_memory_selection(self):
        output = self.terminal(self.client.submit(recipe_task()))
        recipe = output["result"]["recipe"]
        self.assertFalse(output["result"]["executed"])
        self.assertIn(b"Do not exec", self.client.artifact(output["task_id"], "proposed_code"))
        validate_plot_recipe(recipe, recipe_task()["inputs"])
        local = {"local-curve": {"time": [0, 1, 2], "response": [2, 3, 4]}}
        self.assert_protocol("approval_required", lambda: apply_plot_recipe(recipe, local))
        self.assertEqual(apply_plot_recipe(recipe, local, approved=True),
                         {"x": [0, 1, 2], "y": [2, 3, 4], "color_mode": "color"})
        self.assert_protocol("invalid_contract", lambda: apply_plot_recipe({**recipe, "code": "raise SystemExit"}, local, approved=True))
        self.assert_protocol("permission_denied", lambda: validate_plot_recipe(recipe, {"dataset_id": "other", "columns": ["time", "response"]}))
        persisted = b"".join(p.read_bytes() for p in (self.root / output["task_id"]).iterdir() if p.is_file())
        self.assertNotIn(b'"response":[2,3,4]', persisted)

    def test_artifact_tamper_and_path_or_symlink_routes_are_refused(self):
        task_id = self.client.submit(numeric())
        self.terminal(task_id)
        self.assert_protocol("invalid_identifier", lambda: self.client.artifact(task_id, "../../secret"))
        self.assert_protocol("invalid_identifier", lambda: self.client.result("../secret"))
        path = self.root / task_id / "artifact-numerical_result"
        path.write_text("tampered")
        self.assert_protocol("artifact_integrity_error", lambda: self.client.artifact(task_id, "numerical_result"))
        path.unlink()
        outside = Path(self.temp.name) / "private.txt"
        outside.write_text("do-not-read")
        path.symlink_to(outside)
        self.assert_protocol("unsafe_path", lambda: self.client.artifact(task_id, "numerical_result"))
        alias = Path(self.temp.name) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.assert_protocol("unsafe_path", lambda: LocalClient(alias))


if __name__ == "__main__":
    unittest.main()
