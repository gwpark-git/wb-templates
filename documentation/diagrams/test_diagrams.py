#!/usr/bin/env python3
"""Exercise the documentation projection on an isolated two-sheet copy. No service or renderer."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).absolute().parent
sys.path.insert(0, str(HERE))
import build


class DiagramTests(unittest.TestCase):
    """Use one real decision and the collection entry. Copy no other content."""
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.root = self.base / "source"
        self.path = self.root / "diagrams/records.json"
        records = api.load(build.member_path(collection, "diagrams/records.json"))
        self.ids = {"choose-input", "documentation"}
        records["scopes"] = {k: v for k, v in records["scopes"].items() if k in self.ids}
        for field in ("items", "links", "questions"):
            records[field] = [r for r in records[field] if r["scope"] in self.ids]
        tables = records["tables"]
        tables["sheets"] = [s for s in tables["sheets"] if s["id"] in self.ids]
        tables["captions"] = [r for r in tables["captions"] if r["edge"].split(".")[0] in self.ids]
        self.records = records
        self.path.parent.mkdir(parents=True)
        self.write()
        member = next(s for s in tables["sheets"] if s["component"] == "documentation")
        self.catalog = self.root / "templates.json"
        self.catalog.write_text(json.dumps({"name": "wb-templates", "templates": [
            {"id": "documentation", "path": "documentation", "version": member["edition"]}]}))
        for row in tables["sheets"]:
            guide = build.member_path(self.root, row["entry"])
            source = build.member_path(self.root, row["source"])
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("Fixture guide\n")
            row["display"] = "text"
            guide.write_text("Before\n\nAfter\n")
        self.write()
        self.entry = self.root / member["entry"]

    def write(self):
        self.path.write_text(json.dumps(self.records))

    def command(self, *args):
        return subprocess.run([sys.executable, "-IB", str(HERE / "build.py"), str(self.root),
                               "--ontology", str(ontology), *map(str, args)],
                              capture_output=True, text=True, timeout=15)

    def test_candidate_check_and_stale_copy(self):
        """One guide chart and one entry chart each have exactly one placement."""
        for row in self.records["tables"]["sheets"]:
            row["display"] = "entry" if row["id"] == "documentation" else "guide"
        self.write()
        self.entry.write_text("Before\n\n<!-- wb:diagram documentation -->\n" + build.END + "\n\nAfter\n")
        before = self.entry.read_bytes()
        dest = self.base / "candidate"
        result = self.command("--output", dest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.entry.read_bytes(), before)
        self.assertEqual(json.loads(result.stdout)["diagrams"], 2)
        for file in dest.rglob("*"):
            if file.is_file():
                copy = self.root / file.relative_to(dest)
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(file.read_bytes())
        raw = (self.root / "documentation/diagrams/documentation.mmd").read_text()
        self.assertIn(build.block("documentation", raw), self.entry.read_text())
        guide = (self.root / "WORKFLOWS.md").read_text()
        self.assertNotIn(build.block("documentation", raw), guide)
        self.assertIn("[Diagram in the package](documentation/README.md)", guide)
        self.assertIn(build.block("choose-input", (self.root / "diagrams/choose-input.mmd").read_text()), guide)
        self.assertTrue(self.entry.read_text().startswith("Before\n"))
        self.assertTrue(self.entry.read_text().endswith("After\n"))
        self.assertEqual(self.command().returncode, 0)
        self.entry.write_text(self.entry.read_text().replace("|No|", "|Yes|"))
        self.assertIn("Refresh documentation/README.md", self.command().stderr)

    def test_text_without_illustrations(self):
        """Plain decisions remain findable with no markers, Mermaid output or drawing runtime."""
        files, questions, components = build.project(self.root, api)
        self.assertEqual((questions, components), (2, 1))
        self.assertEqual(set(files), {"WORKFLOWS.md"})
        for scope in self.records["scopes"].values():
            for sentence in scope.values():
                self.assertIn(sentence, files["WORKFLOWS.md"])
        self.assertNotIn("mermaid", files["WORKFLOWS.md"].lower())
        (self.root / "WORKFLOWS.md").write_text(files["WORKFLOWS.md"])
        result = self.command()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["questions"], 2)
        self.assertEqual(json.loads(result.stdout)["diagrams"], 0)
        (self.root / "diagrams/choose-input.mmd").write_text("stale")
        self.assertIn("unselected drawing", self.command().stderr)
        (self.root / "diagrams/choose-input.mmd").unlink()
        self.assertEqual(self.command().returncode, 0)

    def test_selection_is_explicit(self):
        """Do not generate or discard a picture silently on an ambiguous or missing placement."""
        row = self.records["tables"]["sheets"][0]
        for value, error in (("auto", "Choose text"), ("entry", "Review placements")):
            row["display"] = value
            self.write()
            with self.assertRaisesRegex(ValueError, error):
                build.project(self.root, api)
        row["display"] = "text"
        self.write()
        self.entry.write_text("<!-- wb:diagram documentation -->\n" + build.END)
        with self.assertRaisesRegex(ValueError, "Review placements"):
            build.project(self.root, api)

    def test_cited_fact_has_no_invented_path(self):
        """One cited item is sufficient for a short fact. A gate still needs both outcomes."""
        records = self.records
        tables = records["tables"]
        row = next(s for s in tables["sheets"] if s["id"] == "documentation")
        key = row["id"]
        item = next(i for i in records["items"] if i["id"] == row["first"])
        item["kind"] = "record"
        records["items"] = [i for i in records["items"] if i["scope"] != key] + [item]
        records["links"] = [e for e in records["links"] if e["scope"] != key]
        tables["captions"] = [x for x in tables["captions"] if not x["edge"].startswith(key + ".")]
        question = next(q for q in records["questions"] if q["scope"] == key)
        question["uses"] = [dict(ref=row["first"], role="basis", reason="Cited record")]
        self.write()
        files, _, _ = build.project(self.root, api)
        self.assertNotIn("mermaid", files["WORKFLOWS.md"].lower())
        item["kind"] = "gate"
        self.write()
        with self.assertRaisesRegex(ValueError, "cited fact"):
            build.project(self.root, api)

    def test_missing_refusal_and_withdrawn_basis(self):
        """A usable view needs the refusal as well as a currently available basis."""
        graph = self.records["tables"]
        row = next(s for s in graph["sheets"] if s["id"] == "documentation")
        nodes = {a["id"]: a for a in self.records["items"] if a["scope"] == row["id"]}
        edges = [e for e in self.records["links"] if e["scope"] == row["id"] and e["predicate"] != "fails"]
        captions = {x["edge"]: x["label"] for x in graph["captions"]}
        with self.assertRaisesRegex(ValueError, "pass and refusal"):
            build.diagram(row, nodes, edges, captions)
        nodes["documentation.source"]["state"] = "withdrawn"
        self.write()
        with self.assertRaisesRegex(ValueError, "unavailable sources"):
            build.project(self.root, api)

    def test_catalog_authority(self):
        """Self-consistent rows cannot silently supersede the component release."""
        data = json.loads(self.catalog.read_text())
        data["templates"][0]["version"] = "99.0.0"
        self.catalog.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "catalog edition"):
            build.project(self.root, api)

    def test_source_and_destination(self):
        """Refuse a linked source, a write below the original and an existing destination."""
        copy = self.base / "copy"
        copy.mkdir()
        for candidate in (copy, self.root / "new"):
            trial = self.command("--output", candidate)
            self.assertNotEqual(trial.returncode, 0)
        self.assertFalse((self.root / "new").exists())
        self.assertEqual(list(copy.iterdir()), [])
        linked = self.base / "outside"
        self.entry.rename(linked)
        self.entry.symlink_to(linked)
        self.assertIn("Symlink", self.command("--output", self.base / "new").stderr)
        self.assertFalse((self.base / "new").exists())

    def test_portable_application_identity(self):
        """Keep all three portable groups visible without placing a page inside a child."""
        catalog = self.root / "applications.json"
        data = {"name": "wb-applications", "schema": "wb.public-applications.catalog.v1",
                "applications": [{"id": "client", "path": "client", "documented_version": "1.0"}],
                "local_candidates": [{"id": "notebook", "path": "notebook", "working_version": "2.0"}],
                "support_components": [{"id": "kits", "path": "manual"}]}
        for folder in ("client", "notebook", "manual"):
            (self.root / folder).mkdir()
            (self.root / folder / "README.md").write_text("Kept by the component owner.")
        catalog.write_text(json.dumps(data))
        expected = {"client": (".", "1.0"), "notebook": (".", "2.0"), "kits": (".", None)}
        self.assertEqual(build.membership(self.root, "wb-applications", api), expected)
        data["local_candidates"][0]["version"] = "1.0"
        catalog.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "catalog edition"):
            build.membership(self.root, "wb-applications", api)
        data["local_candidates"][0].update(version="2.0", path="../notebook")
        catalog.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "component path"):
            build.membership(self.root, "wb-applications", api)

    def test_reserved_syntax(self):
        """Reject executable Mermaid features, even if a field is otherwise descriptive."""
        self.records["items"][0]["label"] = 'Source"] click n_reader "destination"'
        self.write()
        with self.assertRaisesRegex(ValueError, "unsafe or long label"):
            build.project(self.root, api)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("templates", type=Path, help="Local wb-templates development collection")
    parser.add_argument("--ontology", type=Path, required=True, help="Reviewed wb-ontology 0.1.1")
    selected = parser.parse_args()
    collection = build.safe_path(selected.templates)
    ontology = build.safe_path(selected.ontology)
    api = build.load_owner(ontology)
    unittest.main(argv=[sys.argv[0]], verbosity=2)
