"""Exercise terminal transcript rendering without a provider or editor dependency."""

from contextlib import redirect_stdout
from io import StringIO
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from wb_python.api_cli import interact
from wb_python.api_terminal import Submission


class TerminalOutput(StringIO):
    def isatty(self):
        return True


class TranscriptTests(unittest.TestCase):
    def run_turn(self, stream, *, no_color, user_id="user-example"):
        prompt = "질문 \x1b[2J\n  next line"
        reads = iter((Submission(prompt), Submission("/quit", command=True)))
        editor = SimpleNamespace(read=lambda draft: next(reads), discard=lambda: None)
        calls = []

        def turn(text, *, on_event):
            calls.append(text)
            on_event({"text": "fixture "})
            on_event({"text": "answer"})

        tools = SimpleNamespace(user_id=user_id) if user_id is not None else None
        session = SimpleNamespace(
            conversation=SimpleNamespace(tools=tools, pending=None, checkpoint=lambda: None),
            close=lambda _: 0, parking_draft=lambda: None, turn=turn,
        )
        with patch.dict(os.environ, {"TERM": "xterm-256color", "NO_COLOR": no_color}), redirect_stdout(stream):
            self.assertEqual(0, interact(session, None, editor=editor))
        self.assertEqual([prompt], calls)
        return stream.getvalue()

    def test_colored_transcript_retains_multiline_prompt_before_streamed_answer(self):
        output = self.run_turn(TerminalOutput(), no_color="")
        self.assertIn("\x1b[1;34muser-example\x1b[0m\n질문 [2J\n  next line\n"
                      "\x1b[1;32mAssistant\x1b[0m\nfixture answer\n", output)
        self.assertNotIn("\x1b[2J", output)
        self.assertNotIn("\n/quit\n", output)

    def test_no_color_keeps_labels(self):
        output = self.run_turn(TerminalOutput(), no_color="1")
        self.assertIn("\nuser-example\n질문 [2J\n  next line\nAssistant\nfixture answer\n", output)
        self.assertNotIn("\x1b", output)

    def test_redirected_output_uses_plain_labels(self):
        output = self.run_turn(StringIO(), no_color="")
        self.assertIn("\nuser-example\n", output)
        self.assertIn("\nAssistant\nfixture answer\n", output)
        self.assertNotIn("\x1b[1;", output)

    def test_uses_account_id_instead_of_a_hardcoded_name(self):
        output = self.run_turn(StringIO(), no_color="1", user_id="user-fixture")
        self.assertIn("\nuser-fixture\n", output)
        self.assertNotIn("\nuser-example\n", output)

    def test_falls_back_to_user_without_a_displayable_account_id(self):
        for user_id in (None, "user-\x1b[2J"):
            with self.subTest(user_id=user_id):
                output = self.run_turn(TerminalOutput(), no_color="1", user_id=user_id)
                self.assertIn("\nUser\n", output)
                self.assertNotIn("\x1b", output)
