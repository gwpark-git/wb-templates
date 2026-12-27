"""Independent expectations for the stdin-only paragraph reviewer."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
MODULE = BASE / "wb_documentation" if (BASE / "wb_documentation").is_dir() else BASE
sys.path.insert(0, str(MODULE))
try:
    import paragraphs as app
finally:
    sys.path.pop(0)


class Paragraphs(unittest.TestCase):
    def assert_ranges(self, text, expected, fmt="org"):
        result = app.review(text.encode("utf-8"), fmt)
        self.assertEqual(expected, result["lines"])
        self.assertEqual("review" if expected else "clear", result["status"])
        self.assertEqual(sum(b - a for a, b in expected), result["possible_breaks"])

    def test_sentences_and_fixed_column_breaks(self):
        for fmt in ("org", "md"):
            data = "First sentence.\nSecond sentence. Keep the whole\nidea together.\n\nNew topic."
            self.assert_ranges(data, [[1, 3]], fmt)
            self.assertEqual(app.review(data.encode(), fmt)["after_punctuation"], 1)
            self.assert_ranges(data.replace(".\nSecond", ". Second").replace("whole\n", "whole "), [], fmt)

    def test_unicode_and_crlf(self):
        data = "\ufeff첫 문장입니다.\r\n두 번째 문장입니다.\r\n\r\n새 주제입니다.\r\n"
        self.assert_ranges(data, [[1, 2]])
        self.assert_ranges("「これです。」\n次の文。", [[1, 2]], "md")
        self.assertEqual(1, app.review("문장입니다.\n이어집니다.".encode(), "org")["after_punctuation"])

    def test_org_structure(self):
        self.assert_ranges("""#+title: Example
* First
:PROPERTIES:
:CUSTOM_ID: example
:END:
An actual sentence.
| Name | Value |
|------+-------|
| Test | 1 |
#+CAPTION: Data
[[file:data.png]]
* Second
- One
- Two
  - Three
# A comment
: one
: two
""", [])

    def test_lists_can_have_paragraphs(self):
        self.assert_ranges("1. One long\n   sentence.\n   Another.\n2. New.\n   - Item\n     text.\n", [[1, 3], [5, 6]])
        self.assert_ranges("- One\n- Two\n  overlaps.\n  - Three\n    continues.\n", [[2, 3], [4, 5]], "md")

    def test_org_literal_regions_and_quotes(self):
        for kind in ("src sh", "EXAMPLE", "quote", "export html", "verse", "comment"):
            wrapped = "#+BEGIN_" + kind + "\n* Example\nuntrusted\ncontent\n#+end_" + kind.split()[0].lower()
            self.assert_ranges(wrapped + "\nActual text.\nAnother.", [[6, 7]])

    def test_explicit_breaks(self):
        self.assert_ranges("First.\\\\\nSecond.\nThird.", [[2, 3]])
        for marker in ("  ", "\\", "<br />"):
            self.assert_ranges("First." + marker + "\nSecond.\nThird.", [[2, 3]], "md")

    def test_math_and_link_groups(self):
        self.assert_ranges("Equation\n\\[\nx +\ny\n\\]\nNext.", [])
        self.assert_ranges("$$\nx\ny\n$$\n\n[One](a)\n[Two](b)", [], "md")
        self.assert_ranges("[[file:a][A]]\n[[file:b][B]]", [])

    def test_fenced_and_indented_code(self):
        for fence in ("~~~", chr(96) * 3):
            text = fence + fence[0]
            self.assert_ranges(text + "sh\nrun\n" + fence + "\nmore\n" + text
                               + "\n\n    code\n    still code\n\nRead.\nContinue.", [[10, 11]], "md")

    def test_markdown_metadata_and_comments(self):
        self.assert_ranges("---\ntitle: X\nkey: Y\n---\n# Header\n<!-- comment\nmore -->\n> A\n> B\n\nText.", [], "md")
        self.assert_ranges("Name | Other\n:---|---:\nOne | Two\nThree | Four\n\nNext.", [], "md")
        self.assert_ranges("<pre>\nx\ny\n</pre>\n\n# BEGIN session-protocols managed instructions\none\ntwo\n# END session-protocols managed instructions", [], "md")

    def test_unsafe_or_incomplete_input(self):
        for data, fmt in ((b"x\0x", "md"), (b"x\ry", "org"), (b"#+begin_src sh\nx", "org"),
                          (b"\xff", "org"), (b"~~~js\nt", "md"), (b"---\nx: y", "md"),
                          (b"x", "unknown"), (b"a" * (app.MAX_BYTES + 1), "md")):
            with self.assertRaises(ValueError):
                app.review(data, fmt)

    def test_limits_and_no_source_in_a_result(self):
        data = b"secret.\nPrivate.\n\n" * 251
        result = app.review(data, "org")
        self.assertEqual((251, 100, 151), (result["possible_breaks"], len(result["lines"]), result["omitted_ranges"]))
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("Private", json.dumps(result))

    def test_actual_process(self):
        with tempfile.TemporaryDirectory() as d:
            for fmt, data, status in (("md", b"one\ntwo", 3), ("org", b"A. B.\n", 0), ("md", b"\xfe", 2),
                                      ("org", b"#+begin_src sh\ntouch BAD\n#+end_src\n", 0),
                                      ("org", b'#+INCLUDE: "not-an-input.org"\n', 0)):
                run = subprocess.run([sys.executable, "-IB", str(MODULE / "paragraphs.py"), "--format", fmt],
                                     input=data, capture_output=True, cwd=d, timeout=5)
                self.assertEqual(run.returncode, status, run.stderr)
                self.assertEqual(json.loads(run.stdout)["status"], {0: "clear", 2: "invalid", 3: "review"}[status])
                self.assertEqual([], list(Path(d).iterdir()))


if __name__ == "__main__":
    unittest.main()
