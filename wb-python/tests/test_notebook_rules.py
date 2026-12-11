"""Saved Jupyter sources, current releases, per-recipient resources and selective reads."""
import json
from pathlib import Path
import tempfile
import unittest

from wb_python.contracts import encoded
from wb_python.errors import WorkbenchError
from wb_python.notebook_rules import NotebookRules, declarations, digest, rule_rows, select_policy


class NotebookRulesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "studies").mkdir()
        self.doc = self.root / "method α.md"
        self.doc.write_text("before\nright minus left\nafter\n")
        self.cells = [dict(id="r1", metadata={"wb":{"rule":{"version":1,"state":"active"}}},
                           source=['Match sample IDs.\n', 'wb-ref "../method α.md"'])]
        self.audience = dict(profile="field", recipient="methods/A-1", provider="local", model="selected",
                             files={"method α.md":"current"})
        self.policy = dict(root=str(self.root), path="studies/one.ipynb", id="one", max_bytes=65536,
                           audiences=[self.audience], absolute_paths={"/approved/method":"method α.md"})
        self.save()

    def save(self):
        self.origin = {"path": self.policy["path"], "revision": digest(encoded(rule_rows(self.cells)))}
        (self.root / self.policy["path"]).write_text(json.dumps({"cells":self.cells}))

    def resolve(self, **args):
        return NotebookRules(self.policy, self.origin, **{**{k:self.audience[k] for k in
                             ("profile","recipient","provider","model")}, **args})

    def test_scoped_text_and_eager_vs_tool_delivery(self):
        reader = self.resolve()
        manifest = reader.packet(eager=False)
        self.assertNotIn("right minus left", json.dumps(manifest))
        self.assertEqual(manifest["rules"], [{"cell":"r1","text":"Match sample IDs."}])
        ref = manifest["references"][0]["id"]
        result = reader.read(ref, 2, 1)
        self.assertEqual(result["text"], "right minus left\n")
        self.assertEqual(result["sha256"], digest(result["text"].encode()))
        self.assertEqual(reader.packet(eager=True)["documents"][ref], self.doc.read_text())
        self.doc.write_text("changed")
        with self.assertRaisesRegex(WorkbenchError, "during this operation"):
            reader.read(ref, 1, 1)
        self.assertNotEqual(self.resolve().inventory[0]["edition"], result["edition"])

    def test_authenticated_inline_rows_require_the_adopted_revision_and_no_file_grants(self):
        with self.assertRaisesRegex(WorkbenchError, "authenticated saved"):
            self.resolve(saved_rule_rows=rule_rows(self.cells))
        self.audience["files"].clear()
        self.cells[0]["source"] = "Use the paired estimator."
        self.save()
        rows = rule_rows(self.cells)
        (self.root / self.policy["path"]).unlink()
        self.assertEqual(self.resolve(saved_rule_rows=rows).rules, [{"cell": "r1", "text": "Use the paired estimator."}])
        rows[0][2] = "Use an unadopted method."
        with self.assertRaisesRegex(WorkbenchError, "saved Rule Cells differ"):
            self.resolve(saved_rule_rows=rows)

    def test_instruction_source_and_active_origin_required(self):
        self.cells[0]["source"] = 'wb-instruction-ref "/approved/method"'
        self.save()
        self.assertIn(self.doc.read_text(), self.resolve().packet(eager=False)["documents"].values())
        old = dict(self.origin)
        self.cells[0]["metadata"]["wb"]["rule"]["state"] = "inactive"
        self.save()
        self.assertEqual(self.resolve().rules, [])
        self.assertEqual(self.resolve().inventory, [])
        self.origin = old
        with self.assertRaisesRegex(WorkbenchError, "saved Rule Cells differ"):
            self.resolve()

    def test_denials_precede_disclosure(self):
        for who in ({"provider":"other"}, {"recipient":"methods/A-2"}, {"profile":"other"}):
            with self.assertRaisesRegex(WorkbenchError, "unavailable for this recipient"):
                self.resolve(**who)
        self.audience["files"][self.doc.name] = "0"*64
        with self.assertRaisesRegex(WorkbenchError, "approved edition"):
            self.resolve()
        self.audience["files"].clear()
        with self.assertRaisesRegex(WorkbenchError, "Rule Cell r1"):
            self.resolve()
        self.audience["files"][self.doc.name] = "current"
        self.doc.unlink()
        with self.assertRaisesRegex(WorkbenchError, "Rule Cell r1.*method α.md"):
            self.resolve()
        self.doc.symlink_to(self.root/"studies/one.ipynb")
        with self.assertRaises(WorkbenchError):
            self.resolve()

    def test_literal_and_multiple_rules(self):
        self.assertEqual(declarations([["a","active",r'\wb-ref "literal"'],["b","active","A second rule"]]),
                         ([{"cell":"a","text":'wb-ref "literal"'},{"cell":"b","text":"A second rule"}],[]))
        with self.assertRaisesRegex(WorkbenchError, "line 2"):
            declarations([["b","active","one\nwb-ref undocumented"]])
        with self.assertRaises(WorkbenchError):
            rule_rows(self.cells + self.cells)
        with self.assertRaises(WorkbenchError):
            select_policy([self.policy, self.policy], path=self.policy["path"])
        with self.assertRaises(WorkbenchError):
            select_policy(self.policy, path="copy.ipynb")
