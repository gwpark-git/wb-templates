"""Public progress qualification against a mutable, explicitly owned synthetic turn."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wb_python.activity import activity_page
from wb_python.contracts import RequestReference, SessionReference
from wb_python.errors import WorkbenchError

from test_foundation import CWD, CLIENT, OTHER, SESSION, THREAD, TURN


class Source:
    def __init__(self):
        session = SessionReference("selected", THREAD, SESSION, CWD)
        self.ref = RequestReference(session, "q", CLIENT, "b" * 64, TURN, "u1")
        self.state = "inProgress"
        self.entries = []
        self.add("userMessage", "u1", clientId=CLIENT)

    def status(self, ref):
        assert self.ref == ref
        return {"reference": self.ref.as_dict(), "state": self.state}

    def _pages(self, kind, thread, turn):
        assert (kind, thread, turn) == ("items", THREAD, TURN)
        return iter(self.entries)

    def add(self, kind, identity, **fields):
        self.entries.append({"turnId": TURN, "item": {"type": kind, "id": identity, **fields}})

    def comment(self, identity, text):
        self.add("agentMessage", identity, phase="commentary", text=text)


class RequestActivity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.source = Source()

    def page(self, after=None, limit=16, principal="test-reader", handle="a"*64):
        return activity_page(wb=self.source, reference=self.source.ref, handle=handle,
                             principal=principal, directory=self.directory, after=after, limit=limit)

    def test_preterminal_commentary_and_tool_across_independent_readers(self):
        self.source.comment("m1", "Checking the plotting requirements.")
        self.assertEqual(self.page()["items"], [])  # cannot prove last partial is safe
        self.source.add("commandExecution", "t1", command="hidden command", aggregatedOutput="private")
        first = self.page(limit=1)
        self.assertFalse(first["sealed"])
        self.assertTrue(first["more"])
        self.assertEqual(first["items"][0]["text"], "Checking the plotting requirements.")
        self.assertEqual(first, self.page(limit=1))
        second = self.page(after=first["next"])
        self.assertEqual(second["items"][0]["label"], "Command activity")
        self.assertNotIn("hidden command", str(second))
        self.assertNotIn("private", str(second))
        self.assertEqual(self.page(after=second["next"])["items"], [])
        self.source.add("reasoning", "r1", text="private thought")
        self.source.add("agentMessage", "f1", phase="final_answer", text="private result")
        self.source.state = "completed"
        done = self.page(after=second["next"])
        self.assertTrue(done["sealed"])
        self.assertEqual(done["items"], [])
        self.assertEqual([p.name for p in self.directory.iterdir()], ["activity-cursor.key"])

    def test_confirmed_tool_outcome_after_interleaved_messages_is_a_terminal_suffix(self):
        self.source.add("mcpToolCall", "t1", status="inProgress")
        self.source.comment("m1", "Checking the parameters.")
        self.source.add("imageView", "t2")
        before = self.page()
        self.assertEqual([row["seq"] for row in before["items"]], [1, 2, 3])
        self.source.entries[1]["item"]["status"] = "failed"
        self.assertEqual(self.page(before["next"])["items"], [])
        self.source.state = "completed"
        done = self.page(before["next"])
        self.assertEqual(len(done["items"]), 1)
        update = done["items"][0]
        self.assertEqual((update["item"], update["seq"], update["revision"], update["state"]),
                         (before["items"][0]["item"], 4, 2, "failed"))
        self.assertTrue(done["sealed"])

    def test_sensitive_changed_or_shared_turn_stays_private(self):
        self.source.comment("m1", "The token is secret-value.")
        self.source.add("mcpToolCall", "t1", arguments={"private": 4})
        first = self.page()
        self.assertNotIn("secret-value", str(first))
        self.source.entries[1]["item"]["text"] = "Running the regression tests."
        reset = self.page(first["next"])
        self.assertEqual(reset["reason"], "source_changed")
        self.assertEqual(self.page(reset["next"])["items"][0]["text"], "Running the regression tests.")
        self.source.add("userMessage", "steered", clientId=OTHER)
        self.source.comment("m2", "Another person's commentary.")
        ambiguous = self.page()
        self.assertEqual(ambiguous["reason"], "ambiguous_turn")
        self.assertEqual(ambiguous["items"], [])

    def test_cross_turn_cursor_and_foreign_items(self):
        self.source.add("fileChange", "t1")
        cursor = self.page()["next"]
        for kwargs in ({"principal": "other"}, {"handle": "f"*64}):
            with self.assertRaises(WorkbenchError) as caught:
                self.page(cursor, **kwargs)
            self.assertEqual(caught.exception.code, "invalid_activity_cursor")
        self.source.entries[-1]["turnId"] = OTHER
        self.assertEqual(self.page()["reason"], "ambiguous_turn")

    def test_bounded_window_and_closed_projection(self):
        self.source.entries += [{"turnId": TURN, "item": {"type": "fileChange", "id": str(i)}} for i in range(300)]
        beginning = self.page()
        self.assertEqual(beginning["reason"], "window_expired")
        resumed = self.page(beginning["next"])
        self.assertEqual(resumed["items"][0]["seq"], 45)
        self.assertLessEqual(len(resumed["items"]), 16)
        with patch.object(self.source, "_pages", side_effect=WorkbenchError("history_bound", "fixture")):
            self.assertEqual(self.page()["reason"], "source_limit")

    def test_trailing_delimited_commentary_and_private_items(self):
        self.source.add("agentMessage", "private", phase="analysis", text="ineligible")
        self.source.comment("m1", "Comparing the measured values.")
        self.assertEqual(self.page()["items"], [])
        self.source.entries[-1]["item"]["text"] += " The API key is private."
        self.source.state = "completed"
        page = self.page()
        self.assertEqual(len(page["items"]), 1)
        self.assertTrue(page["sealed"])
        self.assertNotIn("ineligible", str(page))
        self.assertNotIn("private", str(page))
