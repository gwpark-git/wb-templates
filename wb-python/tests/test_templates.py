"""Exact owned catalog metadata, deny-default and no child/import traversal."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from wb_python import TemplateCatalog, WorkbenchError
from wb_python.templates import MAX_CATALOG_BYTES


class SelectedCatalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wb-catalog-")
        self.root = Path(self.tmp.name)
        self.path = self.root / "catalog.json"
        self.data = {"schema": "wb.templates.catalog.v1", "name": "synthetic", "version": "1",
                     "templates": [{"id": "synthetic", "path": "not-opened", "entry": "README.md",
                                    "python_import": "never_import_this", "status": "internal-review",
                                    "redistribution": "not-approved", "capabilities": ["metadata"]},
                                   {"id": "foreign", "path": "also-not-opened", "entry": "README.md"}]}
        self.write()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def catalog(self):
        return TemplateCatalog(self.path, allowed_ids=("synthetic",))

    def test_selected_metadata_only_and_each_read_uses_exact_catalog(self):
        from wb_python.templates import read_regular
        with patch("wb_python.templates.read_regular", wraps=read_regular) as read:
            rows = self.catalog().list()
            self.assertEqual([row["id"] for row in rows], ["synthetic"])
            self.assertEqual(rows[0]["redistribution"], "not-approved")
            self.assertEqual(rows[0]["python_import"], "never_import_this")
            self.assertNotIn("capabilities", rows[0])
            self.assertEqual(read.call_args.args, (str(self.path), MAX_CATALOG_BYTES))
            read.assert_called_once()
        rows[0]["status"] = "mutated-return"
        self.assertEqual(self.catalog().get("synthetic")["status"], "internal-review")
        self.assertFalse((self.root / "not-opened").exists())

    def test_kind_is_optional_descriptive_metadata(self):
        self.assertNotIn("kind", self.catalog().get("synthetic"))
        for kind in ("documentation", "sdk"):
            with self.subTest(kind=kind):
                self.data["templates"][0]["kind"] = kind
                self.write()
                self.assertEqual(self.catalog().get("synthetic")["kind"], kind)
                self.assertEqual(TemplateCatalog(self.path).list(), ())

    def test_deny_default_and_unselected_ids_do_not_probe_files(self):
        with patch("wb_python.templates.read_regular", side_effect=AssertionError("no payload read")):
            self.assertEqual(TemplateCatalog(self.root / "absent.json").list(), ())
            with self.assertRaises(WorkbenchError) as caught:
                self.catalog().get("foreign")
            self.assertEqual(caught.exception.code, "template_not_authorized")

    def test_excluded_traversal_and_noncanonical_routes_refuse_before_probes(self):
        for bad in ("/never/external_references/catalog.json", "/never/../catalog.json",
                    "/never/./catalog.json", "relative/catalog.json", "/never//catalog.json",
                    "//never/catalog.json", "/never/new\nline.json"):
            with self.subTest(path=bad), patch.object(Path, "lstat", side_effect=AssertionError("no probe")):
                with self.assertRaises(WorkbenchError):
                    TemplateCatalog(bad, allowed_ids=("synthetic",))

    def test_symlink_file_and_parent_and_nonregular_payload_refuse(self):
        link = self.root / "alias.json"
        link.symlink_to(self.path)
        parent = self.root / "alias-dir"
        parent.symlink_to(self.root, target_is_directory=True)
        for path in (link, parent / "catalog.json", self.root):
            with self.subTest(path=str(path)), self.assertRaises(WorkbenchError):
                TemplateCatalog(path, allowed_ids=("synthetic",)).list()

    def test_bounds_duplicate_ids_json_schema_and_missing_admission(self):
        bad_values = [b'{"schema":1,"schema":2}', b'{"x":NaN}', b"\xff", b"x" * (MAX_CATALOG_BYTES + 1)]
        for raw in bad_values:
            self.path.write_bytes(raw)
            with self.subTest(raw=raw[:20]), self.assertRaises(WorkbenchError):
                self.catalog().list()
        self.write()
        self.data["templates"].append(dict(self.data["templates"][0]))
        self.write()
        with self.assertRaises(WorkbenchError):
            self.catalog().list()
        self.data["templates"] = []
        self.write()
        with self.assertRaises(WorkbenchError) as caught:
            self.catalog().list()
        self.assertEqual(caught.exception.code, "template_unavailable")
        for ids in (("synthetic", "synthetic"), ["t" + str(i) for i in range(33)], "synthetic"):
            with self.assertRaises(WorkbenchError):
                TemplateCatalog(self.path, allowed_ids=ids)

    def test_selected_child_routes_are_validated_without_opening_them(self):
        for field in ("path", "entry"):
            for bad in ("../private", "/absolute", "external_references/no-payload", "nested/external_references/x"):
                self.data["templates"][0][field] = bad
                self.write()
                with self.subTest(field=field, bad=bad), self.assertRaises(WorkbenchError):
                    self.catalog().list()
            self.data["templates"][0][field] = "README.md"

    def test_filesystem_lookup_failures_are_sanitized_without_private_paths(self):
        with patch("wb_python.templates.read_regular", side_effect=PermissionError("PRIVATE lookup path")):
            with self.assertRaises(WorkbenchError) as caught:
                self.catalog().list()
        self.assertNotIn("PRIVATE", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
