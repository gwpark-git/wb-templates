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
            guide.write_text("Before\n\n<!-- wb:diagram " + row["id"] + " -->\n" + build.END + "\n\nAfter\n")
        self.entry = self.root / member["entry"]

    def write(self):
        self.path.write_text(json.dumps(self.records))

    def command(self, *args):
        return subprocess.run([sys.executable, "-IB", str(HERE / "build.py"), str(self.root),
                               "--ontology", str(ontology), *map(str, args)],
                              capture_output=True, text=True, timeout=15)

    def test_candidate_check_and_stale_copy(self):
        """Create the candidate outside the source and verify both representations."""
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
        self.assertIn(build.block("documentation", raw), (self.root / "WORKFLOWS.md").read_text())
        self.assertTrue(self.entry.read_text().startswith("Before\n"))
        self.assertTrue(self.entry.read_text().endswith("After\n"))
        self.assertEqual(self.command().returncode, 0)
        self.entry.write_text(self.entry.read_text().replace("|No|", "|Yes|"))
        self.assertIn("Refresh documentation/README.md", self.command().stderr)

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
    parser.add_argument("--ontology", type=Path, required=True, help="Reviewed wb-ontology 0.1.0")
    selected = parser.parse_args()
    collection = build.safe_path(selected.templates)
    ontology = build.safe_path(selected.ontology)
    api = build.load_owner(ontology)
    unittest.main(argv=[sys.argv[0]], verbosity=2)
