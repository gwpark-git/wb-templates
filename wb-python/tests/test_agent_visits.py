import hashlib
import os
from contextlib import contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from wb_python._visit_native import VisitNative, tool_executable
from wb_python._visit_tools import VisitTools
from wb_python.errors import WorkbenchError
from wb_python.agent_visits import default_policy


class ToolTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tools = VisitTools(["calculate", "artifact"], self.root, nullcontext)

    def test_nearest_policy_or_explicit_environment(self):
        outer = self.root / ".codex/agent-visits.json"
        outer.parent.mkdir()
        outer.touch()
        sub = self.root / "project/sub"
        sub.mkdir(parents=True)
        with patch.dict(os.environ, {"WB_AGENT_VISIT_CONFIG": ""}):
            self.assertEqual(default_policy(sub), str(outer))
            inner = sub.parent / ".codex/agent-visits.json"
            inner.parent.mkdir()
            inner.touch()
            self.assertEqual(default_policy(sub), str(inner))
        with patch.dict(os.environ, {"WB_AGENT_VISIT_CONFIG": "/selected/config.json"}):
            self.assertEqual(default_policy(sub), "/selected/config.json")

    def test_tool_bundle_requires_matching_pinned_binaries_in_a_private_directory(self):
        original = self.root / "reviewed"
        original.write_bytes(b"synthetic executable")
        original.chmod(0o555)
        bundle = self.root / "bundle"
        bundle.mkdir(mode=0o700)
        selected = bundle / "codex"
        selected.write_bytes(original.read_bytes())
        selected.chmod(0o555)
        helper = bundle / "codex-code-mode-host"
        helper.write_bytes(b"synthetic tool adapter")
        helper.chmod(0o555)
        policy = dict(executable=str(original), sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
                      tool_bundle=dict(executable=str(selected),
                                       code_mode_host_sha256=hashlib.sha256(helper.read_bytes()).hexdigest()))
        self.assertEqual(tool_executable(policy), selected)
        helper.chmod(0o755)
        helper.write_bytes(b"different edition")
        with self.assertRaises(WorkbenchError):
            tool_executable(policy)
        helper.unlink()
        helper.symlink_to(original)
        with self.assertRaises(WorkbenchError):
            tool_executable(policy)
        helper.unlink()
        helper.write_bytes(b"synthetic tool adapter")
        helper.chmod(0o555)
        undeclared = bundle / "other-executable"
        undeclared.touch()
        with self.assertRaises(WorkbenchError):
            tool_executable(policy)
        undeclared.unlink()
        bundle.chmod(0o777)
        with self.assertRaises(WorkbenchError):
            tool_executable(policy)

    def test_artifacts_are_immutable_private_and_confined(self):
        save = dict(action="save", name="units.txt", content="metres")
        saved = self.tools.call("wb_visit_artifact", save)
        self.assertEqual(self.tools.call("wb_visit_artifact", save), saved)
        self.assertEqual(self.tools.call("wb_visit_artifact", dict(action="read", name="units.txt"))["text"], "metres")
        for change in ({"content": "seconds"}, {"name": "../external"}, {"name": "/tmp/external"}):
            with self.assertRaises(WorkbenchError):
                self.tools.call("wb_visit_artifact", {**save, **change})
        (self.root / "artifacts/link").symlink_to(self.root / "artifacts/units.txt")
        with self.assertRaises(WorkbenchError):
            self.tools.call("wb_visit_artifact", dict(action="read", name="link"))

    def test_calculations_and_effect_authority(self):
        summary = self.tools.call("wb_visit_calculate", {"operation": "summary", "values": [2, 4, 6]})
        self.assertEqual(summary, {"count": 3, "mean": 4, "min": 2, "max": 6, "sample_sd": 2.0})
        for invalid in ([], [False], [float("nan")]):
            with self.assertRaises(WorkbenchError):
                self.tools.call("wb_visit_calculate", {"operation": "summary", "values": invalid})
        with self.assertRaises(WorkbenchError):
            self.tools.call("wb_visit_calculate", {"operation": "dot", "values": [1], "second": [2, 3]})
        with self.assertRaises(WorkbenchError):
            VisitTools([], self.root, nullcontext).call("wb_visit_artifact", {})
        @contextmanager
        def withdrawn():
            raise PermissionError("fixture revoked")
            yield
        with self.assertRaises(PermissionError):
            VisitTools(["artifact"], self.root, withdrawn).call(
                "wb_visit_artifact", dict(action="save", name="absent", content="test"))
        self.assertFalse((self.root / "artifacts/absent").exists())

    def test_native_tool_caller_cannot_cross_turn_or_namespace(self):
        native = object.__new__(VisitNative)
        native.active_turn = ("thread-a", "turn-a")
        native.tools = self.tools
        packet = dict(threadId="thread-a", turnId="turn-a", tool="wb_visit_calculate",
                      arguments={"operation": "dot", "values": [3], "second": [4]})
        self.assertEqual(native._tool_request(packet), {"dot": 12.0})
        for other in ({"threadId": "thread-b"}, {"turnId": "turn-b"}, {"namespace": "unregistered"}):
            with self.assertRaises(WorkbenchError):
                native._tool_request({**packet, **other})

    def test_settlement_digest_matches_original_and_duplicate_turns_refuse(self):
        op = "1baf46ec-b908-4639-9bd1-bd703ad32c8c"
        worker = {"thread": "t", "session": "s", "cwd": str(self.root)}
        native = object.__new__(VisitNative)
        native.cwd = worker["cwd"]
        message = {"type": "userMessage", "clientId": op, "content": [{"type": "text", "text": "source"}]}
        turn = {"id": op, "status": "completed", "items": [message, {"type": "agentMessage", "text": "answer"}]}
        view = {"id": "t", "sessionId": "s", "cwd": str(self.root), "turns": [turn]}
        native._call = lambda method, params: {"thread": view}
        digest = hashlib.sha256(b"source").hexdigest()
        self.assertEqual(native.result(worker, op, None, input_sha256=digest)["answer"], "answer")
        with self.assertRaisesRegex(WorkbenchError, "digest differs"):
            native.result(worker, op, None, input_sha256="0" * 64)
        view["turns"].append(turn)
        with self.assertRaisesRegex(WorkbenchError, "Several native effects"):
            native.result(worker, op, "source")


if __name__ == "__main__":
    unittest.main()
