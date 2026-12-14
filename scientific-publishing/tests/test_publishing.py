"""Behavior checks across source selection, effects, tools and output packages."""
from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

from wb_scientific_publishing import org, pandoc, pipeline
from wb_scientific_publishing.policy import Scope, PublicationError, digest, canonical
from wb_scientific_publishing.integrations import import_verified_artifact
from wb_scientific_publishing.package import archive_package

QUARTO = os.environ.get("WB_TEST_QUARTO")


def png():
    def chunk(kind, payload):
        return struct.pack('!I', len(payload)) + kind + payload + struct.pack('!I', zlib.crc32(kind + payload))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', 1, 1, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b'\x00\x20\x60\x80')) + chunk(b'IEND', b'')


class PublishingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("WB_TEST_WORK"))
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.inputs = self.work / "input"
        self.inputs.mkdir()
        self.scope = Scope([self.inputs])

    def source(self, text, name="source.org"):
        p = self.inputs / name
        p.write_text(text)
        return p

    def tool(self):
        if not QUARTO: self.skipTest("Set WB_TEST_QUARTO for actual Pandoc/Quarto checks")
        return QUARTO

    def error(self, code, function, *args, **kwargs):
        with self.assertRaises(PublicationError) as caught:
            function(*args, **kwargs)
        self.assertEqual(code, caught.exception.code)

    def plan(self, text, **kwargs):
        return pipeline.create_plan(self.source(text), self.scope, self.tool(), **kwargs)

    def test_bullets_are_intent_and_examples_are_not(self):
        text = "#+begin_example\n* WB_PUBLISH\n- execution :: enabled\n#+end_example\n* WB_PUBLISH :noexport:\n- audience :: Graduate students\n** Instructions\n- Explain the observable first.\n* Model\nScience.\n"
        settings, free, _ = org.parse_instructions(text)
        self.assertEqual("Graduate students", settings["audience"])
        self.assertEqual(["Explain the observable first."], free)
        self.assertEqual("disabled", settings["execution"])

    def test_unknown_conflicting_and_invalid_fields(self):
        for body, code in (("- magic :: x", "unknown_directive"),
                           ("- title :: A\n- title :: B", "conflicting_directive"),
                           ("- incremental :: maybe", "invalid_directive"),
                           ("- application :: unknown", "unknown_preset")):
            with self.subTest(code=code):
                self.error(code, org.parse_instructions, "* WB_PUBLISH\n" + body)

    def test_execution_and_deployment_cannot_be_granted(self):
        for line in ("execution :: enabled", "deployment :: github-pages"):
            self.error("forbidden_policy", org.parse_instructions, "* WB_PUBLISH\n- " + line)

    def test_footer_fields_reject_active_or_malformed_content(self):
        for url in ("javascript:alert(1)", "http://example.org", "https://user:secret@example.org", "https://[broken"):
            self.error("invalid_footer", org.parse_instructions, "* WB_PUBLISH\n- footer-url :: " + url)
        self.error("invalid_footer", org.parse_instructions, "* WB_PUBLISH\n- footer-text :: <script>bad()</script>")
        self.error("invalid_directive", org.parse_instructions, "* WB_PUBLISH\n- provenance-display :: execute")

    def test_scope_symlink_and_output_overlap(self):
        outside = self.work / "private.txt"
        outside.write_text("secret")
        self.error("scope_escape", self.scope.read, self.inputs / ".." / "private.txt")
        (self.inputs / "link").symlink_to(outside)
        self.error("symlink_path", self.scope.read, self.inputs / "link")
        self.error("output_overlap", self.scope.output, self.inputs / "generated")
        self.error("excluded_path", self.scope.path, self.inputs / "external_references" / "unread")

    def test_exclusion_observed_without_reading_payload(self):
        secret = self.inputs / "secret"
        secret.mkdir()
        (secret / "payload").write_text("private")
        scoped = Scope([self.inputs], [secret])
        with patch("os.open", side_effect=AssertionError("File should not be opened")):
            self.error("excluded_path", scoped.read, secret / "payload")

    def test_selection_is_deterministic_and_private_content_absent(self):
        text = "* WB_PUBLISH :noexport:\n- include :: A\n- exclude :: Omit\n* A\nMath \\(x^2\\).\n** Omit\nUnwanted\n* Private :private:\nPRIVATE_SENTINEL\n* Other\nOther\n"
        a, b = self.plan(text), self.plan(text)
        self.assertEqual(canonical(a), canonical(b))
        self.assertEqual(["A"], [s["title"] for s in a["sections"]])
        self.assertNotIn("PRIVATE_SENTINEL", canonical(a))
        self.assertNotIn("WB_PUBLISH", canonical(a["sections"]))

    def test_ambiguous_missing_and_private_selectors(self):
        text = "* A\n** Same\nOne\n* B\n** Same\nTwo\n* Secret :private:\nprivate\n"
        for selector, code in (("Same", "ambiguous_heading"), ("Missing", "missing_heading"), ("Secret", "private_selection")):
            self.error(code, self.plan, text, override={"include": [selector]})

    def test_missing_figure_is_blocking(self):
        self.error("missing_source", self.plan, "* Model\n[[file:missing.png]]\n")

    def test_external_asset_and_active_markup_are_rejected(self):
        self.error("remote_asset", self.plan, "* A\n[[https://example.org/private.png]]\n")
        self.error("unsupported_raw", self.plan, "* A\n#+begin_export html\n<script>alert(1)</script>\n#+end_export\n")
        self.error("unsupported_org", self.plan, "#+INCLUDE: private.org\n* A\nText\n")

    def test_svg_all_urls_are_checked(self):
        payload = b'<svg xmlns="http://www.w3.org/2000/svg"><path style="fill:url(#safe);stroke:url(https://example.org/x)"/></svg>'
        self.error("unsafe_svg", pipeline._check_svg, payload)

    def test_interaction_caption_cannot_inject_qmd(self):
        self.source("<p>Saved interactive output</p>", "plot.html")
        (self.inputs / "plot.png").write_bytes(png())
        plan = self.plan("* A\nText\n", interactions=[{"section":"A","html":"plot.html","static":"plot.png",
                         "caption":"]\n{{< include private.org >}}"}])
        self.error("invalid_interaction", pipeline.generate, plan, self.scope, self.tool(), self.work / "injection")

    def test_source_metadata_cannot_add_filters_or_shortcodes(self):
        text = "---\nfilters: [hostile.lua]\n---\n## A\nA scientific explanation.\n"
        source = self.source(text, "input.md")
        plan = pipeline.create_plan(source, self.scope, self.tool())
        out = pipeline.generate(plan, self.scope, self.tool(), self.work / "metadata")
        self.assertNotIn("hostile.lua", (out / "project/publication.qmd").read_text())
        injected = self.plan("* WB_PUBLISH\n- title :: {{< include private.org >}}\n* A\nText\n")
        self.error("source_shortcode", pipeline.generate, injected, self.scope, self.tool(), self.work / "shortcode")

    def test_multisource_bibliography_and_link_provenance(self):
        self.source('[{"id":"other","type":"book","title":"Secondary reference"}]', "other.json")
        self.source("#+bibliography: other.json\n* Secondary\n[cite:@other]\n", "secondary.org")
        self.source("* Linked source\nNot selected as scientific content.\n", "linked.org")
        plan = self.plan("* WB_PUBLISH\n- sources :: secondary.org\n* A\n[[file:linked.org][Original note]]\n")
        self.assertEqual(["other"], plan["citations"])
        self.assertIn("root0/linked.org", {s["id"] for s in plan["sources"]})
        self.assertNotIn("Not selected as scientific content", canonical(plan["sections"]))
        out = pipeline.generate(plan, self.scope, self.tool(), self.work / "linked")
        self.assertIn("root0/linked.org", (out / "project/source-map.html").read_text())

    def test_citation_and_math_survive_with_filtered_bibliography(self):
        self.source(json.dumps([{"id":"selected","type":"book","title":"Example"},
                                {"id":"private","title":"DO_NOT_COPY"}]), "refs.json")
        plan = self.plan("#+bibliography: refs.json\n* A\n\\[ x^2+y^2=1. \\]\n[cite:@selected]\n")
        self.assertEqual(1, pandoc.math_count([s["blocks"] for s in plan["sections"]]))
        self.assertEqual(["selected"], plan["citations"])
        self.assertEqual(["selected"], [r["id"] for r in plan["references"]])
        self.error("missing_citation", self.plan, "* A\n[cite:@missing]\n")

    def test_org_heading_links_and_excluded_target(self):
        text = "* A\n[[*B][see B]]\n* B\nText\n"
        plan = self.plan(text)
        self.assertIn("#" + plan["sections"][1]["id"], canonical(plan["sections"][0]))
        self.error("excluded_cross_reference", self.plan, text, override={"include": ["A"]})

    def test_links_to_two_sections_of_one_source_keep_distinct_destinations(self):
        self.source("* First\n:PROPERTIES:\n:CUSTOM_ID: first\n:END:\nFirst detail.\n"
                    "* Second\n:PROPERTIES:\n:CUSTOM_ID: second\n:END:\nSecond detail.\n", "details.org")
        plan = self.plan("* WB_PUBLISH :noexport:\n- sources :: details.org\n* Summary\n"
                         "[[file:details.org#first][First detail]]\n"
                         "[[file:details.org#second][Second detail]]\n")
        linked = [source for source in plan['sources'] if source.get('anchor')]
        self.assertEqual({'first', 'second'}, {source['original_fragment'] for source in linked})
        self.assertEqual(2, len({source['anchor'] for source in linked}))
        for source in linked:
            self.assertIn('source-map.html#' + source['anchor'], canonical(plan['sections']))

    def test_free_instructions_need_agent_decisions(self):
        text = "* WB_PUBLISH :noexport:\n- Explain the observable.\n* A\nText\n"
        plan = self.plan(text)
        self.error("agent_review_required", pipeline.generate, plan, self.scope, self.tool(), self.work / "blocked")
        plan = self.plan(text, decisions={"Explain the observable.": "The selected source paragraph defines it explicitly."})
        pipeline.generate(plan, self.scope, self.tool(), self.work / "resolved")

    def test_changed_source_and_malicious_plan_are_rejected(self):
        plan = self.plan("* A\nText\n")
        hostile = copy.deepcopy(plan)
        hostile["sections"][0]["blocks"].append({"t":"RawBlock", "c":["html","<script>fetch('/private')</script>"]})
        self.error("unsupported_raw", pipeline.generate, hostile, self.scope, self.tool(), self.work / "hostile")
        self.source("* A\nChanged\n")
        self.error("source_changed", pipeline.generate, plan, self.scope, self.tool(), self.work / "stale")

    def test_agent_adaptation_records_source_and_reason(self):
        plan = self.plan("* A\nThe original explanation.\n")
        revised = pipeline.adapt_section(plan, plan["sections"][0]["id"], "An introductory explanation of $x$.", "Adapt depth for beginners.", self.tool())
        out = pipeline.generate(revised, self.scope, self.tool(), self.work / "adapted")
        self.assertEqual("required", revised["transformations"][0]["researcher_review"])
        self.assertIn("introductory explanation", (out / "project/publication.qmd").read_text())
        changed = copy.deepcopy(plan)
        changed["sections"][0]["blocks"].append({"t":"Para","c":[{"t":"Str","c":"New claim"}]})
        self.error("unrecorded_adaptation", pipeline.generate, changed, self.scope, self.tool(), self.work / "unrecorded")

    def test_notebook_saved_outputs_without_cell_execution(self):
        marker = self.work / "EXECUTED"
        notebook = {"nbformat":4, "cells":[{"cell_type":"markdown","source":["## Saved\n"]},
                    {"cell_type":"code","source":[f"open({str(marker)!r}, 'w').write('bad')"],
                     "outputs":[{"output_type":"display_data","data":{"image/png":base64.b64encode(png()).decode()}}]}]}
        source = self.source(json.dumps(notebook), "saved.ipynb")
        plan = pipeline.create_plan(source, self.scope, self.tool())
        out = pipeline.generate(plan, self.scope, self.tool(), self.work / "notebook")
        self.assertFalse(marker.exists())
        self.assertEqual(1, len(list((out / "project/assets").iterdir())))
        notebook["cells"][1]["outputs"][0]["data"] = {"text/html":"<script>bad()</script>"}
        source.write_text(json.dumps(notebook))
        self.error("interactive_fallback_required", pipeline.create_plan, source, self.scope, self.tool())

    def test_interaction_requires_static_and_blocks_external_resource(self):
        self.source('<script src="https://example.org/x.js"></script>', "plot.html")
        (self.inputs / "plot.png").write_bytes(png())
        plan = self.plan("* A\nText\n", interactions=[{"section":"A","html":"plot.html","static":"plot.png","caption":"Example"}])
        self.error("interactive_external_resource", pipeline.generate, plan, self.scope, self.tool(), self.work / "blocked")
        self.error("invalid_interaction", self.plan, "* A\nText\n", interactions=[{"section":"A","html":"plot.html","caption":"No static"}])
        self.error("live_backend_not_supported", self.plan, "* WB_PUBLISH\n- interactive :: live\n* A\nText\n")

    def test_generated_project_changes_block_tool_invocation(self):
        plan = self.plan("* A\nText\n")
        out = pipeline.generate(plan, self.scope, self.tool(), self.work / "package")
        (out / "project/publication.qmd").write_text("---\nfilters: [hostile.lua]\n---\n")
        with patch.object(pipeline, "command", side_effect=AssertionError("Tool must not run")):
            self.error("project_changed", pipeline.render, out, self.tool())

    def test_repeated_generation_equivalent_and_sources_unchanged(self):
        plan = self.plan("* A\n\\[ a=b+c \\]\n")
        before = (self.inputs / "source.org").read_bytes()
        a = pipeline.generate(plan, self.scope, self.tool(), self.work / "a")
        b = pipeline.generate(plan, self.scope, self.tool(), self.work / "b")
        def content(root):
            return {p.relative_to(root).as_posix(): digest(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
        self.assertEqual(content(a), content(b))
        self.assertEqual(before, (self.inputs / "source.org").read_bytes())

    def test_plan_cli_output_cannot_write_into_source(self):
        source = self.source("* A\nText\n")
        result = subprocess.run([sys.executable,"-B","-m","wb_scientific_publishing","--quarto",self.tool(),"plan",
            "--root",str(self.inputs),"--source",str(source),"--output",str(self.inputs / "unsafe.json")], capture_output=True, text=True)
        self.assertEqual(2, result.returncode)
        self.assertIn("output_overlap", result.stderr)
        self.assertFalse((self.inputs / "unsafe.json").exists())

    def test_cross_format_render_and_archive_observe_no_execution(self):
        marker = self.work / "EXECUTED"
        (self.inputs / "plot.png").write_bytes(png())
        source = self.source("* A\n\\[ a=b+c. \\]\n#+begin_notes\nSpeaker note retained.\n#+end_notes\n* Figure\n[[file:plot.png]]\n\n* Code\n#+begin_src python\n" + f"open({str(marker)!r}, 'w').write('bad')\n" + "#+end_src\n")
        before = source.read_bytes()
        plan = pipeline.create_plan(source, self.scope, self.tool(), override={"outputs":["revealjs","pptx","html"],
            "footer-text":"Research Workbench · Template", "footer-url":"https://github.com/gwpark-git/agentic-workbench-knowledge",
            "footer-link-text":"agentic-workbench-knowledge", "provenance-display":"notes"})
        out = pipeline.generate(plan, self.scope, self.tool(), self.work / "rendered")
        report = pipeline.render(out, self.tool())
        self.assertEqual("PASS", report["status"], report)
        self.assertEqual({"slides.html","publication.pptx","notes.html"}, {x["path"] for x in report["outputs"]})
        html = (out / "project/slides.html").read_text()
        self.assertIn("Research Workbench",html)
        self.assertIn('href="https://github.com/gwpark-git/agentic-workbench-knowledge"',html)
        self.assertIn("wb-publication-footer",html)
        pptx = next(item for item in report["outputs"] if item["path"].endswith(".pptx"))
        self.assertGreaterEqual(pptx["math_objects"], 1)
        self.assertGreaterEqual(pptx["speaker_notes"], 1)
        self.assertFalse(marker.exists())
        self.assertEqual(before, source.read_bytes())
        a = archive_package(out, self.work / "a.zip")
        b = archive_package(out, self.work / "b.zip")
        self.assertEqual(digest(a.read_bytes()), digest(b.read_bytes()))
        pipeline.render(out, self.tool())
        self.assertFalse(marker.exists())
        # Deliberately break a generated output and confirm the validator detects it.
        (out / "project/slides.html").write_text('<a href="missing.html">missing</a>')
        bad = pipeline.validate(out)
        self.assertEqual("FAIL", bad["status"])
        self.assertIn("broken_local_link", {f["code"] for f in bad["findings"]})
        self.assertIn("math_conversion", {f["code"] for f in bad["findings"]})

    def test_artifact_bridge_only_reads_existing_verified_bytes(self):
        class Client:
            def __init__(self): self.calls=[]
            def result(self, task):
                self.calls.append("result")
                return {"state":"succeeded","artifacts":[{"id":"figure","bytes":3,"sha256":digest(b"abc")}],"provenance":{}}
            def artifact(self, task, artifact):
                self.calls.append("artifact")
                return b"abc"
            def submit(self, *args): raise AssertionError("No submission permitted")
            def start(self, *args): raise AssertionError("No worker permitted")
        client = Client()
        path = import_verified_artifact(client, "existing", "figure", self.work / "import.png", scientific_review="review-record#case")
        self.assertEqual(b"abc", path.read_bytes())
        self.assertEqual(["result","artifact"], client.calls)
        with patch.object(client,"artifact",return_value=b"changed"):
            self.error("artifact_integrity", import_verified_artifact, client,"existing","figure",self.work / "bad.png",scientific_review="review")

    def test_fault_detection_scope_and_privacy(self):
        # Narrow temporary faults; production source is not modified.
        outside = self.work / "outside"
        outside.write_text("secret")
        with patch.object(Scope, "path", lambda self, path: Path(path)):
            with self.assertRaises(AssertionError):
                self.error("scope_escape", self.scope.read, outside)
        text = "* Visible\nText\n* Secret :private:\nPRIVATESENTINEL\n"
        clean = self.plan(text)
        self.assertNotIn("PRIVATESENTINEL", canonical(clean))
        def faulty(text):
            _, heads = org.structure(text)
            return text, heads, []
        with patch.object(org, "content_text", faulty):
            compromised = self.plan(text)
            with self.assertRaises(AssertionError):
                self.assertNotIn("PRIVATESENTINEL", canonical(compromised))
