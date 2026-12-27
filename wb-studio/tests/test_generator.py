"""Exercise only the public scaffold in a temporary directory."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "create_workspace.py"

class GeneratorTests(unittest.TestCase):
    def test_creation_and_fresh_destination(self):
        with tempfile.TemporaryDirectory() as parent:
            target = Path(parent) / "study"
            args = [sys.executable, "-B", str(SCRIPT), "--workspace", str(target)]
            result = json.loads(subprocess.check_output(args))
            recipe = json.loads((target / "recipe.json").read_text())
            self.assertEqual(result["files_created"], len(recipe["files"]) + 1)
            for entry in recipe["files"]:
                self.assertEqual(hashlib.sha256((target / entry["path"]).read_bytes()).hexdigest(), entry["sha256"])
            config = json.loads((target / "config.json").read_text())
            self.assertEqual(config["file_scopes"], [])
            self.assertEqual(config["native_sessions"], [])
            welcome = (target / "documents/WELCOME.org").read_text(encoding="utf-8")
            self.assertIn("comments and context. No research result", welcome)
            self.assertIn("exact source excerpt.\n\nThe illustrative relation", welcome)
            self.assertIn("Application SQLite", (target / "WORKSPACE.org").read_text(encoding="utf-8"))
            self.assertGreater(subprocess.run(args, capture_output=True).returncode, 0)
            alias = Path(parent) / "alias"
            alias.symlink_to(target, target_is_directory=True)
            self.assertGreater(subprocess.run(args[:-1] + [str(alias / "escape")], capture_output=True).returncode, 0)
            self.assertFalse((target / "escape").exists())

if __name__ == "__main__":
    unittest.main()
