"""Outcome and forbidden-effect checks for completed interactive task reuse."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_publishing import png
from wb_scientific_publishing.handoff import capture_completed_task, read_handoff
from wb_scientific_publishing.pipeline import create_plan, generate, validate
from wb_scientific_publishing.policy import Scope, PublicationError, canonical, digest

REVIEW = {"record":"synthetic-review#case", "statement":"Saved synthetic output checked against its declared example.",
          "limitations":["This is a fixture, not solver or experimental validation."],"data_kind":"synthetic"}


class CompletedClient:
    def __init__(self):
        self.calls = []
        self.payload = b'{"schema":"native.fixture.v1","array":[[1,2],[3,4]]}'
        self.envelope = {"schema":"wb.interactive.result.v1", "state":"succeeded", "task_id":"t-example",
            "result":{"schema":"native.fixture.v1", "inspection_only":True,"new_solver_run":False,
                      "shape":[2,2],"limitations":["Native sampled data; no mesh connectivity."],
                      "nested":{"arbitrary_native_units":"unchanged"}},
            "execution":{"generated_code_executed":False,"fixed_backend_operation_executed":True},
            "validation":{"request":"passed","operation_allowlist":"passed"},"output_approval":"not-recorded",
            "provenance":{"operation":"native_inspection","interface_version":"0.2.0", "parameters":{"stride":4},
                          "resource_sha256":{"baseline":{"member":"approved","sha256":"a"*64}}},
            "artifacts":[{"id":"native","media_type":"application/json","bytes":len(self.payload),"sha256":digest(self.payload)}],
            "logs":[{"private":"LOGS_MUST_NOT_BE_COPIED"}]}
    def result(self, task):
        self.calls.append(("result",task))
        return self.envelope
    def artifact(self, task, artifact):
        self.calls.append(("artifact",artifact))
        return self.payload
    def submit(self, *args): raise AssertionError("Publishing must not submit")
    def start(self, *args): raise AssertionError("Publishing must not start")
    def status(self, *args): raise AssertionError("Publishing must not poll")


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("WB_TEST_WORK"))
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.inputs = self.work / "inputs"
        self.inputs.mkdir()
        self.client = CompletedClient()
        self.image = self.inputs / "saved.png"
        self.image.write_bytes(png())
        self.file_scope = Scope([self.inputs])
    def capture(self, name="capture", **kwargs):
        return capture_completed_task(self.client,"t-example", self.work / name,
            artifact_ids=["native"],review=REVIEW,**kwargs)
    def error(self, code, func, *args, **kwargs):
        with self.assertRaises(PublicationError) as caught: func(*args, **kwargs)
        self.assertEqual(code,caught.exception.code)
    def quarto(self):
        if not os.environ.get("WB_TEST_QUARTO"): self.skipTest("Actual Quarto required")
        return os.environ["WB_TEST_QUARTO"]

    def test_completed_capture_preserves_native_result_and_only_selected_bytes(self):
        before = copy.deepcopy(self.client.envelope)
        capture = self.capture(figures=[{"id":"native-view","path":self.image,"caption":"Saved native view"}],file_scope=self.file_scope)
        scope = Scope([capture])
        summary, members = read_handoff(capture / "handoff.json", scope)
        snapshot = json.loads((capture / "task-result.json").read_text())
        self.assertEqual(before["result"], snapshot["result"])
        self.assertEqual(before, self.client.envelope)
        self.assertEqual([("result","t-example"),("artifact","native")], self.client.calls)
        self.assertNotIn("LOGS_MUST_NOT_BE_COPIED", snapshot)
        self.assertNotIn("logs",snapshot)
        self.assertFalse(summary["native_context"]["new_solver_run"])
        self.assertEqual("not-recorded", summary["upstream_output_approval"])
        self.assertEqual(png(),(capture / "figures/native-view.png").read_bytes())
        self.assertEqual(5,len(members))

    def test_no_waiting_and_no_capture_of_failed_or_unverified_results(self):
        self.client.envelope["state"] = "running"
        self.error("task_not_succeeded",self.capture)
        self.assertFalse((self.work / "capture").exists())
        self.client.envelope["state"] = "succeeded"
        self.client.envelope["execution"]["generated_code_executed"] = True
        self.error("unverified_execution",self.capture)

    def test_native_scalar_or_list_is_not_forced_into_an_array_schema(self):
        self.client.envelope["result"] = [1,{"native":"value"}]
        capture = self.capture()
        summary,_ = read_handoff(capture / "handoff.json",Scope([capture]))
        self.assertEqual({},summary["native_context"])
        self.assertEqual([1,{"native":"value"}],json.loads((capture / "task-result.json").read_text())["result"])

    def test_tampered_artifact_and_returned_python_are_blocked_before_output(self):
        with patch.object(self.client,"artifact",return_value=b"tampered"):
            self.error("artifact_integrity",self.capture)
        self.client.envelope["artifacts"][0]["media_type"] = "text/x-python"
        with patch.object(self.client,"artifact",side_effect=AssertionError("Do not adopt returned Python")):
            self.error("unsupported_artifact",self.capture)
        self.assertFalse((self.work / "capture").exists())

    def test_caller_figures_need_scope_and_output_separation(self):
        figure = {"id":"view","path":self.work / "outside.png","caption":"Saved view"}
        self.error("scope_escape",self.capture,figures=[figure],file_scope=self.file_scope)
        self.error("output_overlap",capture_completed_task,self.client,"t-example",self.inputs / "generated",
            review=REVIEW,protected_roots=[self.inputs])
        self.error("invalid_capture_text",self.capture,figures=[{"id":"view","path":self.image,"caption":"Bad\n#+include: private"}],file_scope=self.file_scope)

    def test_handoff_tampering_and_path_escape_are_rejected(self):
        capture = self.capture()
        manifest_path = capture / "handoff.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["members"][0]["path"] = "../private.json"
        manifest["capture_sha256"] = digest(canonical({k:v for k,v in manifest.items() if k != "capture_sha256"}))
        manifest_path.write_text(json.dumps(manifest))
        self.error("invalid_handoff_path",read_handoff,manifest_path,Scope([self.work]))
        fresh = self.capture(name="fresh")
        (fresh / "artifacts/native.json").write_bytes(b"changed")
        self.error("handoff_changed",read_handoff,fresh / "handoff.json",Scope([fresh]))

    def test_org_binds_task_evidence_and_generation_rechecks_it(self):
        capture = self.capture(figures=[{"id":"view","path":self.image,"caption":"Saved native view"}],file_scope=self.file_scope)
        scope = Scope([capture])
        plan = create_plan(capture / "publication.org",scope,self.quarto())
        self.assertEqual("Completed native inspection task", plan["title"])
        self.assertEqual(1,len(plan["interactive_handoffs"]))
        output = generate(plan,scope,self.quarto(),self.work / "publication")
        package = json.loads((output / "publication-manifest.json").read_text())
        self.assertEqual("native_inspection",package["interactive_handoffs"][0]["operation"])
        self.assertIn("new_solver_run",(output / "project/source-map.html").read_text())
        self.assertTrue((output / "interactive-handoffs.json").exists())
        (output / "interactive-handoffs.json").write_text("[]")
        report = validate(output)
        self.assertIn("interactive_provenance_changed",{f["code"] for f in report["findings"]})
        edited = copy.deepcopy(plan)
        edited["interactive_handoffs"][0]["native_context"].pop("new_solver_run")
        self.error("handoff_changed",generate,edited,scope,self.quarto(),self.work / "unsafe")
        (capture / "review.json").write_text("changed")
        self.error("source_changed",generate,plan,scope,self.quarto(),self.work / "stale")

    def test_capture_preserves_old_directory_before_touching_client(self):
        self.capture()
        with patch.object(self.client,"result",side_effect=AssertionError("Do not access client on overwrite")):
            self.error("output_exists",self.capture)

    def test_capture_rejects_unstructured_selection_and_nonfinite_result(self):
        self.error("invalid_selection",capture_completed_task,self.client,"t-example",self.work / "bad",
                   artifact_ids="native",review=REVIEW)
        self.error("invalid_identifier",capture_completed_task,self.client,"t-example",self.work / "bad",
                   artifact_ids=[{"path":"untrusted"}],review=REVIEW)
        self.client.envelope["result"]["value"] = float("nan")
        self.error("invalid_result",self.capture)
