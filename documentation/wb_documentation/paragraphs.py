"""Review ordinary prose in a UTF-8 Org or Markdown stream. No execution or rewriting."""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Iterator

MAX_BYTES = 4 * 1024 * 1024
MAX_RANGES = 100
BULLET = re.compile(r"(?:[-+*]|\d{1,9}[.)])(?:[ \t]+|$)")
SENTENCE = re.compile(r"""[.!?。！？…][\]"')»’”*_`]*$""")
ORG_BLOCK = re.compile(r"#\+begin(_[\w-]+|:)(?:\s|$)", re.I)
MD_FENCE = re.compile(r"(`{3,}|~{3,})")
HTML_BLOCK = re.compile(r"<(pre|code|script|style|table|textarea|svg|math|blockquote|div|details|figure)\b", re.I)
CELL = re.compile(r":?-+:?")
LINK = re.compile(r"\[\[[^\]]+\](?:\[[^\]]*\])?\]|\[[^\]]+\]\([^)]+\)")


def _separator(line: str) -> bool:
    """A Markdown table may omit the outer pipes."""
    cells = line.strip().strip("|").split("|")
    return len(cells) >= 2 and all(CELL.fullmatch(cell.strip()) for cell in cells)


def _block(s: str, org: bool, first: bool) -> tuple[str, str] | None:
    """Identify common literal and structured regions. Never expand or fetch their content."""
    if org:
        match = ORG_BLOCK.match(s)
        if match:
            return "end", "#+end" + match[1].lower()
        if re.fullmatch(r":[\w@#%+-]+:", s) and s.lower() != ":end:":
            return "end", ":end:"
        if s.startswith(r"\begin{") and "}" in s:
            return "end", r"\end{" + s[7:].partition("}")[0] + "}"
    else:
        if s.startswith("# BEGIN ") and s.endswith(" managed instructions"):
            return "end", "# END " + s[8:]
        if first and s in ("---", "+++"):
            return "header", s
        match = MD_FENCE.match(s)
        if match:
            return "fence", match[1]
        if s.startswith("<!--") and "-->" not in s:
            return "html", "-->"
        tag = HTML_BLOCK.match(s)
        if tag and f"</{tag[1].lower()}>" not in s.lower():
            return "html", f"</{tag[1].lower()}>"
    if s in ("$$", r"\["):
        return "end", "$$" if s == "$$" else r"\]"
    return None


def _closes(s: str, mode: str, token: str) -> bool:
    if mode == "fence":
        return len(s) >= len(token) and not s.strip(token[0])
    if mode == "header":
        return s == token or (token == "---" and s == "...")
    if mode == "html":
        return token in s.lower()
    return s.casefold() == token.casefold()


def _structural(s: str, org: bool) -> bool:
    if not s or s.startswith("|") or re.fullmatch(r"[-=*_]{3,}", s):
        return True
    if org:
        return bool(re.match(r"^(?:#(?:\s|$|GWP:|\+(?:[\w.-]+:|end[_:]))|\*+\s|:(?:\s|$)"
                             r"|(?:SCHEDULED|DEADLINE|CLOSED):\s|\\(?:begin|end)\{)", s, re.I))
    return bool(re.match(r"^(?:#{1,6}(?:\s|$)|>|:::|<!--|<[/!]?[A-Za-z][^>]*>|!\[|\[[^]]+\]:)", s)
                or re.fullmatch(r"(?:[-*_][ \t]*){3,}", s))


def _forced(line: str, org: bool) -> bool:
    if org:
        return line.rstrip().endswith("\\\\")
    return (line.endswith("  ") or (len(line) - len(line.rstrip("\\"))) % 2 == 1
            or bool(re.search(r"<br\s*/?>\s*$", line, re.I)))


def breaks(text: str, fmt: str) -> Iterator[tuple[int, bool]]:
    """Yield line numbers immediately before possible prose wraps and a punctuation hint.

    This is a conservative reading aid, not a document parser. A range may need a
    separate paragraph or an intentional break. Check the source and its owner.
    """
    if fmt not in ("org", "md"):
        raise ValueError("Choose org or md")
    org = fmt == "org"
    lines = text.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
    region = None
    prior = None
    list_column = None
    table = quoted = False
    for i, line in enumerate(lines, 1):
        s = line.strip()
        column = len(line) - len(line.lstrip(" \t"))
        if region:
            if _closes(s, *region):
                region = None
            continue
        if not s:
            prior = list_column = None
            table = quoted = False
            continue
        if not org:
            if quoted or s.startswith(">"):
                quoted = True
                prior = None
                continue
            if column >= 4 and (list_column is None or column >= list_column + 4):
                prior = None
                continue
            table = "|" in s and (table or (i < len(lines) and _separator(lines[i])))
        region = _block(s, org, i == 1)
        if (region or table or _structural(s, org)
                or s.startswith(("→ ", "│ ", "├─", "└─"))):
            prior = list_column = None
            continue
        bullet = BULLET.match(s)
        if bullet:
            prior = None
            list_column = column + bullet.end()
        elif list_column is not None and column < list_column:
            if org:
                prior = None
            list_column = None
        if prior is not None and not (LINK.fullmatch(s) and LINK.fullmatch(prior)):
            yield i - 1, bool(SENTENCE.search(prior))
        prior = None if _forced(line, org) else s
    if region:
        raise ValueError("Check the end of a block, drawer or header")


def review(data: bytes, fmt: str) -> dict:
    """Return bounded locations without printing the supplied prose."""
    if len(data) > MAX_BYTES or b"\0" in data or b"\r" in data.replace(b"\r\n", b""):
        raise ValueError("Use UTF-8 text with LF or CRLF, up to 4 MiB")
    ranges = []
    count = sentences = total = last = 0
    for line, hint in breaks(data.decode("utf-8-sig"), fmt):
        count += 1
        sentences += hint
        if line != last:
            total += 1
            if total <= MAX_RANGES:
                ranges.append([line, line + 1])
        elif total <= MAX_RANGES:
            ranges[-1][1] = line + 1
        last = line + 1
    return dict(status="review" if count else "clear", format=fmt, possible_breaks=count,
                after_punctuation=sentences, lines=ranges, omitted_ranges=total - len(ranges))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Read stdin. Exit 0 for no candidates, 3 for review, 2 for invalid input. "
        "Check structure and authorship before editing. A clear result cannot certify a document."))
    parser.add_argument("--format", required=True, choices=("org", "md"))
    args = parser.parse_args()
    try:
        result = review(sys.stdin.buffer.read(MAX_BYTES + 1), args.format)
    except ValueError as exc:
        message = "Use UTF-8 input" if isinstance(exc, UnicodeError) else str(exc)
        print(json.dumps(dict(status="invalid", error=message)))
        return 2
    print(json.dumps(result))
    return 3 if result["possible_breaks"] else 0


if __name__ == "__main__":
    sys.exit(main())
