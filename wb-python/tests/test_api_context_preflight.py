"""Exercise the chat boundary without a client, a model or a live Profile."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from wb_python.api_cli import main
from wb_python.api_workbench import ApiWorkbench
from wb_python.errors import WorkbenchError


class ContextPreflight(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = root = Path(area.name).resolve()
        (root / ".codex").mkdir()
        (root / "work").mkdir()
        (root / ".codex/session-protocols.json").write_text('{"runtime_work_root":"work"}')
        (root / "helpers").mkdir()
        helpers = {}
        for key in ("session", "activity", "agent", "context"):
            path = "helpers/profile_activity.py" if key == "activity" else f"helpers/{key}.py"
            (root / path).write_text("# fixture")
            helpers[key] = {"path": path, "sha256": sha256((root / path).read_bytes()).hexdigest()}
        with patch("wb_python.api_workbench.ProfileAccess"):
            self.wb = ApiWorkbench(root, {"agent_root": "roles", "helpers": helpers})
        self.context = root / helpers["context"]["path"]
        self.scope = root / "scope.json"
        self.startup = {"agent_profile": "reader", "sources": [{"heading": "Units"}]}

    def test_only_the_local_session_helper_receives_exact_caller_identifiers(self):
        body = (b'import json, os\nprint(json.dumps({k:v for k,v in os.environ.items() '
                b'if k.startswith("CODEX_")}))\n')
        for key in ("session", "context"):
            helper = self.wb.helpers[key]
            (self.root / helper["path"]).write_bytes(body)
            helper["sha256"] = sha256(body).hexdigest()
        for identifiers in ({}, {"CODEX_THREAD_ID": "caller"}, {"CODEX_SESSION_ID": "foreign"},
                            {"CODEX_THREAD_ID": "caller", "CODEX_SESSION_ID": "foreign"}):
            with self.subTest(caller=identifiers), patch.dict(os.environ, identifiers, clear=True):
                os.environ["CODEX_HOME"] = "private-home"
                os.environ["CODEX_UNRELATED"] = "private"
                self.assertEqual(self.wb.session_helper("profiles"), identifiers)
                self.assertEqual(self.wb.call("context"), {})

    def test_chat_refuses_before_client_or_session(self):
        self.context.write_text("# changed")
        self.scope.write_text(json.dumps({"startup": self.startup}))
        args = ["--workspace", str(self.root), "--config", "unused.json", "chat",
                "--environment", "fixture", "--profile", "demo", "--agent-profile", "reader",
                "--model", "fixture", "--budget-usd", "1",
                "--input-usd-per-million", "2", "--output-usd-per-million", "8"]
        for selection in (["--section", "book.org", "Units"], ["--workbench-scope", self.scope.name]):
            errors = StringIO()
            with self.subTest(selection=selection), patch("wb_python.api_cli.require_editor"), \
                    patch.object(ApiWorkbench, "from_file", return_value=self.wb), \
                    patch.object(self.wb, "list_profiles", return_value=["demo"]), \
                    patch.object(self.wb, "list_agent_profiles", return_value=[{"name": "reader"}]), \
                    patch.object(self.wb, "open_session") as opener, \
                    patch("wb_python.api_cli.openai_client") as sdk, \
                    redirect_stderr(errors), redirect_stdout(StringIO()):
                self.assertEqual(main(args + selection), 2)
                self.assertIn("helper_changed [operation=verify_helper", errors.getvalue())
                sdk.assert_not_called()
                opener.assert_not_called()

    def test_unused_helper_and_workspace_sections_are_independent(self):
        del self.wb.helpers["context"]
        self.wb.preflight_context(None, "reader")
        self.scope.write_text(json.dumps({"startup": self.startup}))
        self.wb.preflight_context(self.scope.name, "other")
        with self.assertRaisesRegex(WorkbenchError, "configured helper"):
            self.wb.preflight_context(self.scope.name, "reader")
        self.scope.write_text(json.dumps({"startup": self.startup, "provider_read_roots": ["docs"]}))
        self.wb.preflight_context(self.scope.name, "reader", sections=True)
        self.startup["sources"][0]["heading"] = None
        self.scope.write_text(json.dumps({"startup": self.startup}))
        self.wb.preflight_context(self.scope.name, "reader")

    def test_verification_does_not_cache_approval_or_execute_a_helper(self):
        self.wb.preflight_context(None, "reader", sections=True)
        self.context.write_text("# changed")
        with patch.object(self.wb, "run_checked_helper") as run:
            with self.assertRaisesRegex(WorkbenchError, "differs from"):
                self.wb.call("context")
            run.assert_not_called()
        for raw in ('[]', '{"startup":{"sources":1}}', '{"a":1,"a":2}'):
            self.scope.write_text(raw)
            with self.assertRaises(WorkbenchError):
                self.wb.preflight_context(self.scope.name, "reader")
