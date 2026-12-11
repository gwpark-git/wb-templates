import importlib.util
from types import SimpleNamespace
import unittest
from uuid import uuid4

from wb_python.errors import WorkbenchError


@unittest.skipUnless(importlib.util.find_spec("tornado"), "Optional native Main entry")
class MainTuiContract(unittest.TestCase):
    def setUp(self):
        from wb_python.main_tui import start_text

        self.start = start_text
        self.main = SimpleNamespace(
            thread=str(uuid4()), cwd="/selected", studies=SimpleNamespace(_route={"model": "study"})
        )
        self.operation = str(uuid4())
        self.prompt = dict(
            threadId=self.main.thread,
            clientUserMessageId=self.operation,
            cwd=self.main.cwd,
            model="study",
            turnTrigger="user",
            approvalPolicy="never",
            input=[{"type": "text", "text": "Question"}],
        )

    def test_native_client_operation_and_explicit_text(self):
        self.assertEqual(self.start(self.main, self.prompt), (self.operation, "Question"))
        for changes in (
            {"threadId": str(uuid4())},
            {"clientUserMessageId": "missing"},
            {"toolOutput": {}},
            {"permissions": "other"},
            {"turnTrigger": "automated"},
            {"cwd": "/another"},
            {"model": "other"},
            {
                "collaborationMode": {
                    "mode": "default",
                    "settings": {"developer_instructions": "other"},
                }
            },
            {"input": [{"type": "localImage", "path": "/other"}]},
        ):
            with self.subTest(changes=changes), self.assertRaises(WorkbenchError):
                self.start(self.main, self.prompt | changes)
