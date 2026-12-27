"""Behavior oracles."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wb_documentation import engine


class DocumentationContracts(unittest.TestCase):
    """Exercise the explicit local documentation workflow with temporary fixtures."""
    def test_catalog_matches_the_selected_engine(self):
        """The public discover response must identify this build and its unchanged structure set."""
        from wb_documentation import __version__
        catalog = engine.discover()
        self.assertEqual(catalog["version"], __version__)
        self.assertEqual(len({t["id"] for t in catalog["templates"]}), 13)

    def setUp(self):
        """Write two selected sources and an isolated documentation task."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "inputs"
        self.root.mkdir()
        self.source = self.root / "index.md"
        self.source.write_text("# Example\n\n## Readable details\n\nStatic body.\n")
        self.runner = self.base / "trusted_runner.py"
        self.runner.write_text("raise AssertionError('The engine must never run this caller-owned file')\n")
        self.task_path = self.root / "task.json"
        self.task = {"schema": "wb.documentation.task.v1", "id": "example", "title": "Example",
                     "template": "website", "template_version": "1.0.0", "document_version": "1.0.0",
                     "entry": "index.md", "sources": ["index.md"], "claims": []}
        self.save()

    def save(self):
        """Write the current test task fixture for the next explicit stage."""
        engine.save_json(self.task_path, self.task)

    def authorization(self):
        """Create a task-bound authorization from current source pins."""
        path = self.base / "authorization.json"
        auth = {"schema": "wb.documentation.authorization.v1", "task_id": "example", "mode": "executable-verification",
                "recipe_id": "studio-session-org", "authorized": True,
                "runner": {"path": self.runner.name, "sha256": engine.digest(self.runner.read_bytes())},
                "source_pins": engine.plan(self.task_path)["source_pins"], "privileges": {"local-fixture": True}}
        engine.save_json(path, auth)
        return path

    def test_default_and_evidence_modes_refuse_caller_launch_without_process(self):
        """Require the default and evidence modes to refuse execution without touching the runner."""
        for mode in (None, "evidence-review"):
            with self.subTest(mode=mode):
                if mode:
                    self.task["mode"] = mode
                else:
                    self.task.pop("mode", None)
                self.save()
                auth = self.authorization()
                with patch("subprocess.run", side_effect=AssertionError("No subprocess allowed")):
                    gate = engine.verification_gate(self.task_path, auth)
                    engine.plan(self.task_path)
                    engine.review(self.task_path)
                launches = []
                if gate["allowed"]:
                    launches.append("caller launch")
                self.assertEqual(launches, [], "A/B must prevent the caller from starting application behavior evaluation")
                self.assertEqual(gate["status"], "blocked")

    def test_c_authorization_and_privilege_gate_before_fixture(self):
        """Open the explicit gate only once the caller provides permissions and current pins."""
        self.task["mode"] = "executable-verification"
        self.save()
        self.assertFalse(engine.verification_gate(self.task_path)["allowed"])
        auth = self.authorization()
        self.assertTrue(engine.verification_gate(self.task_path, auth, request={"required_privileges": ["local-fixture"]})["allowed"])
        gate = engine.verification_gate(self.task_path, auth, request={"required_privileges": ["host-install"]})
        self.assertEqual(gate["status"], "blocked")
        self.assertIn("privilege", gate["reason"])
        self.assertFalse((self.base / "fixture").exists())
        self.runner.write_text("# changed source\n")
        self.assertFalse(engine.verification_gate(self.task_path, auth)["allowed"])

    def test_traversal_symlink_and_exclusions_rejected_before_read(self):
        """Reject traversal, aliases and excluded inputs before content access."""
        outside = self.base / "private.md"
        outside.write_text("# Preserve\n")
        for member, exclusions, code in (("../private.md", [], "scope-escape"),
                                          ("external_references/no-probe.md", [], "scope-escape"),
                                          ("index.md", ["index.md"], "excluded-path")):
            with self.subTest(member=member, exclusions=exclusions):
                self.task.update(entry=member, sources=[member], exclusions=exclusions)
                self.save()
                with self.assertRaises(engine.DocumentationError) as caught:
                    engine.plan(self.task_path)
                self.assertEqual(caught.exception.code, code)
        link = self.root / "linked.md"
        link.symlink_to(outside)
        self.task.update(entry="linked.md", sources=["linked.md"], exclusions=[])
        self.save()
        with self.assertRaises(engine.DocumentationError) as caught:
            engine.plan(self.task_path)
        self.assertEqual(caught.exception.code, "symlink-path")
        self.assertEqual(outside.read_text(), "# Preserve\n")

    def test_source_effects_rejected_and_inert_code_accepted(self):
        """Compare inert examples with intake refusals for active instructions."""
        for text in ("---\nfilters: [payload.lua]\n---\n# Example\n", "# Example\n```{python}\nprint(1)\n```\n", "# Example\n{{< include secret.md >}}\n", "#+include: secret.org\n"):
            with self.subTest(text=text):
                self.source.write_text(text)
                with self.assertRaises(engine.DocumentationError):
                    engine.plan(self.task_path)
        self.source.write_text("# Example\n```python\nprint('inert example')\n```\n")
        self.assertEqual(engine.plan(self.task_path)["mode"], "documentation-only")

    def add_evidence(self):
        """Attach a selected existing log and explicit claim mapping to the fixture."""
        path = self.root / "retained.log"
        path.write_text("A version-pinned retained observation.\n")
        self.task["evidence"] = [{"id": "ev", "path": path.name, "sha256": engine.digest(path.read_bytes()),
                                  "kind": "existing-test-log", "source_version": "fixture-v1", "supports": ["claim"]}]
        self.task["claims"] = [{"id": "claim", "text": "A bounded behavior", "source_version": "fixture-v1",
                                "status": "supported-by-existing-evidence", "evidence": ["ev"]}]
        self.save()
        return path

    def test_evidence_never_upgrades_documentation_or_unsupported_claim(self):
        """Limit support to the requested mode and the claims actually linked to evidence."""
        retained = self.add_evidence()
        self.assertEqual(engine.review(self.task_path)["claims"][0]["status"], "not-evaluated")
        self.task["mode"] = "evidence-review"
        self.save()
        self.assertEqual(engine.review(self.task_path)["claims"][0]["status"], "supported-by-existing-evidence")
        self.task["claims"][0]["source_version"] = "changed-v2"
        self.save()
        self.assertEqual(engine.review(self.task_path)["claims"][0]["status"], "blocked")
        retained.write_text("Different evidence is not the earlier result.\n")
        with self.assertRaises(engine.DocumentationError) as caught:
            engine.review(self.task_path)
        self.assertEqual(caught.exception.code, "source-pin-mismatch")

    def test_existing_evidence_cannot_be_called_executed(self):
        """Refuse an executed-test claim when the declared evidence was a retained log."""
        self.add_evidence()
        self.task["mode"] = "evidence-review"
        self.task["claims"][0]["status"] = "verified-by-executed-test"
        self.save()
        self.assertEqual(engine.review(self.task_path)["claims"][0]["status"], "blocked")
        with self.assertRaises(engine.DocumentationError) as caught:
            engine.review(self.task_path, self.base / "must-not-read.json")
        self.assertEqual(caught.exception.code, "mode-forbids-execution-evidence")

    def test_partial_pair_keeps_first_output_and_reports_missing_second(self):
        """Use an isolated publisher fixture to preserve the first artifact when the pair fails."""
        self.task.update(template="revealjs", publication={"outputs": ["revealjs", "pptx"]})
        self.save()
        output = self.base / "products"
        class Policy:
            @staticmethod
            def Scope(*args):
                return object()
        class Publisher:
            @staticmethod
            def create_plan(*args, **kwargs):
                return {}
            @staticmethod
            def generate(plan, scope, quarto, package):
                (package / "project").mkdir(parents=True)
                engine.save_json(package / "publication-manifest.json", {"rendered": []})
            @staticmethod
            def render(package, quarto, targets):
                if targets == ["pptx"]:
                    raise ValueError("controlled missing PPTX fault")
                (package / "project/slides.html").write_text("<h1>Retained first output</h1>")
                engine.save_json(package / "publication-manifest.json", {"rendered": ["slides.html"]})
                return {"status": "PASS", "findings": []}
            @staticmethod
            def validate(package):
                return {"status": "PASS", "findings": []}
        with patch.object(engine, "_publisher", return_value=(Publisher, Policy)):
            result = engine.build(self.task_path, output, "operator-publisher", "operator-quarto")
        self.assertEqual(result["status"], "failed")
        self.assertTrue((output / "project/slides.html").is_file())
        self.assertFalse((output / "project/publication.pptx").exists())
        self.assertEqual(result["rendered"], ["slides.html"])
        self.assertEqual(result["attempts"][1]["status"], "failed")
        qa = engine.read_json(output / "publication-qa.json")
        self.assertEqual(qa["status"], "FAIL")
        self.assertIn({"code": "requested_output_failed", "format": "pptx"}, qa["findings"])

    def test_maintenance_impact_names_changed_source_and_conservative_claim_review(self):
        """Use changed source pins to require a rebuild and claim review."""
        self.task["claims"] = [{"id": "affected", "text": "Documentation contract", "status": "not-evaluated"}]
        self.save()
        baseline = self.base / "baseline.json"
        engine.save_json(baseline, engine.plan(self.task_path))
        self.assertFalse(engine.impact(self.task_path, baseline)["rebuild_required"])
        self.source.write_text("# Example\n\nChanged source for a new edition.\n")
        with patch("subprocess.run", side_effect=AssertionError("Impact must not execute")):
            result = engine.impact(self.task_path, baseline)
        self.assertEqual(result["changed"], [{"path": "index.md", "role": "source"}])
        self.assertEqual(result["affected_claims"], ["affected"])
        self.assertFalse(result["new_verification_authorized"])

    def execution_receipt(self, scenarios):
        """Synthetic attestation fixture; no application execution occurs here."""
        implementation = {"application.py": engine.digest("synthetic implementation edition")}
        version = engine.digest(engine.canonical(implementation))
        self.task["mode"] = "executable-verification"
        self.task["claims"] = [{"id": "C-CLAIM", "text": "Initially unevaluated behavior",
                                "status": "not-evaluated", "source_version": version, "evidence": []}]
        self.save()
        receipt = {"schema": "wb.documentation.execution.v1", "task_id": self.task["id"],
                   "recipe_id": "studio-session-org", "gate_sha256": "0" * 64,
                   "runner": {"path": str(self.runner), "sha256": engine.digest(self.runner.read_bytes())},
                   "source_pins": engine.plan(self.task_path)["source_pins"],
                   "implementation_pins": implementation, "application_tests_executed": True,
                   "executed_at": "2026-11-19T00:00:00+00:00", "scenarios": scenarios,
                   "status": "PASS", "limitations": ["Synthetic receipt for report-boundary testing only."]}
        path = self.base / "execution.json"
        engine.save_json(path, receipt)
        return path, receipt

    def test_c_receipt_derives_initial_status_by_scenario_id_or_claim_id_without_circular_asset(self):
        """Associate authorized scenario results with the intended claim IDs."""
        for scenario in ({"id": "C-CLAIM", "status": "verified-by-executed-test", "observation": "Fixture observation"},
                         {"id": "SCENARIO-1", "claim_id": "C-CLAIM", "status": "verified-by-executed-test"}):
            with self.subTest(scenario=scenario):
                path, receipt = self.execution_receipt([scenario])
                with patch("subprocess.run", side_effect=AssertionError("Report must not execute")):
                    result = engine.review(self.task_path, path)
                self.assertEqual(result["claims"][0]["status"], "verified-by-executed-test")
                self.assertEqual(result["claims"][0]["source_version"], self.task["claims"][0]["source_version"])
                self.assertEqual(result["execution"]["implementation_pins"], receipt["implementation_pins"])
                self.assertEqual(result["claims"][0]["execution_receipt_sha256"], engine.digest(path.read_bytes()))
                self.assertEqual(self.task.get("evidence", []), [])
                self.assertEqual(engine.read_json(self.task_path)["claims"][0]["status"], "not-evaluated")

    def test_c_receipt_requires_matching_scenario_execution_and_current_version(self):
        """Require a matching execution identity and a known source version."""
        for scenarios in ([], [{"id": "OTHER-CLAIM", "status": "verified-by-executed-test"}]):
            with self.subTest(scenarios=scenarios):
                path, _ = self.execution_receipt(scenarios)
                self.assertEqual(engine.review(self.task_path, path)["claims"][0]["status"], "not-evaluated")
        path, receipt = self.execution_receipt([{"id": "C-CLAIM", "status": "verified-by-executed-test"}])
        receipt["application_tests_executed"] = False
        engine.save_json(path, receipt)
        with self.assertRaises(engine.DocumentationError) as caught:
            engine.review(self.task_path, path)
        self.assertEqual(caught.exception.code, "invalid-receipt")
        receipt["application_tests_executed"] = True
        engine.save_json(path, receipt)
        self.task["claims"][0].pop("source_version")
        self.save()
        self.assertEqual(engine.review(self.task_path, path)["claims"][0]["status"], "blocked")
        self.task["claims"][0]["source_version"] = "different-implementation-version"
        self.save()
        self.assertEqual(engine.review(self.task_path, path)["claims"][0]["status"], "blocked")
        receipt["source_pins"][0]["sha256"] = "f" * 64
        engine.save_json(path, receipt)
        with self.assertRaises(engine.DocumentationError) as caught:
            engine.review(self.task_path, path)
        self.assertEqual(caught.exception.code, "source-pin-mismatch")

    def test_execution_receipt_cannot_upgrade_a_b_and_failed_scenario_cannot_become_pass(self):
        """Prevent invalid mode promotion and preserve failed executed outcomes."""
        path, _ = self.execution_receipt([{"id": "C-CLAIM", "status": "verified-by-executed-test"}])
        for mode in ("documentation-only", "evidence-review"):
            with self.subTest(mode=mode):
                self.task["mode"] = mode
                self.save()
                self.assertEqual(engine.review(self.task_path)["claims"][0]["status"], "not-evaluated")
                with self.assertRaises(engine.DocumentationError) as caught:
                    engine.review(self.task_path, path)
                self.assertEqual(caught.exception.code, "mode-forbids-execution-evidence")
        path, _ = self.execution_receipt([{"id": "first", "claim_id": "C-CLAIM", "status": "verified-by-executed-test"},
                                           {"id": "required-second", "claim_id": "C-CLAIM", "status": "failed"}])
        self.assertEqual(engine.review(self.task_path, path)["claims"][0]["status"], "failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
