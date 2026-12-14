"""Bounded Org instruction/heading structure; Pandoc owns content parsing."""
from __future__ import annotations

import csv
import re
from urllib.parse import urlsplit

from .policy import PublicationError

FIELDS = {"application", "audience", "outputs", "title", "include", "exclude",
          "emphasis", "duration", "interactive", "visibility", "execution",
          "deployment", "sources", "bibliography", "reference-pptx", "incremental",
          "supplementary-notes", "depth", "handoffs", "footer-text", "footer-url",
          "footer-link-text", "provenance-display"}
LIST_FIELDS = {"outputs", "include", "exclude", "sources", "bibliography", "handoffs"}
PRESETS = {"scientific-lecture", "research-presentation", "research-website"}
FORMATS = {"revealjs", "pptx", "html"}


def heading(line):
    stripped = line.rstrip("\n")
    count = len(stripped) - len(stripped.lstrip("*"))
    if not count or len(stripped) <= count or stripped[count] != " ":
        return None
    title = stripped[count:].strip()
    tags = []
    match = re.search(r"\s+(:[A-Za-z0-9_@#%:]+:)$", title)
    if match:
        tags = match[1].strip(":").split(":")
        title = title[:match.start()].rstrip()
    return count, title, tags


def structure(text):
    """Respect opaque blocks/drawers so example headings never become intent."""
    lines = text.splitlines(keepends=True)
    heads, blocks, parents = [], [], []
    drawer = False
    for index, line in enumerate(lines):
        marker = re.match(r"^\s*#\+(begin|end)_([a-z0-9_]+)\b", line, re.I)
        if marker:
            action, kind = marker.groups()
            if action.lower() == "begin":
                blocks.append(kind.lower())
            elif blocks and blocks[-1] == kind.lower():
                blocks.pop()
            continue
        if blocks:
            continue
        if line.strip().upper() == ":END:":
            drawer = False
            continue
        if re.fullmatch(r"\s*:[A-Z_]+:\s*", line):
            drawer = True
            continue
        if drawer:
            if heads and line.strip().upper().startswith(":CUSTOM_ID:"):
                heads[-1]["custom_id"] = line.strip().split(":", 2)[-1].strip()
            continue
        item = heading(line)
        if item:
            level, title, tags = item
            while parents and parents[-1]["level"] >= level:
                parents.pop()
            entry = {"level": level, "title": title, "tags": tags, "line": index + 1,
                     "start": index, "path": "/".join([x["title"] for x in parents] + [title])}
            heads.append(entry)
            parents.append(entry)
    if blocks:
        raise PublicationError("unclosed_org_block", "An Org block is not closed.")
    for position, item in enumerate(heads):
        item["end"] = next((other["start"] for other in heads[position + 1:]
                            if other["level"] <= item["level"]), len(lines))
    return lines, heads


def parse_instructions(text, override=None):
    lines, heads = structure(text)
    publish = [item for item in heads if item["title"].casefold() == "wb_publish"]
    if len(publish) > 1:
        raise PublicationError("conflicting_instructions", "Use one WB_PUBLISH subtree per source.")
    settings, free = {}, []
    if publish:
        item = publish[0]
        literal = []
        for line in lines[item["start"] + 1:item["end"]]:
            marker = re.match(r"^\s*#\+(begin|end)_([a-z0-9_]+)\b", line, re.I)
            if marker:
                if marker[1].lower() == "begin": literal.append(marker[2].lower())
                elif literal and literal[-1] == marker[2].lower(): literal.pop()
                continue
            if literal or heading(line) or not line.strip():
                continue
            bullet = re.match(r"^\s*[-+]\s+(.*)", line)
            value = bullet[1].strip() if bullet else line.strip()
            field = re.fullmatch(r"([a-z][a-z0-9-]*)\s*::\s*(.*)", value, re.I)
            if not field:
                free.append(value)
                continue
            key, value = field[1].lower(), field[2].strip()
            if key not in FIELDS:
                raise PublicationError("unknown_directive", f"Unknown publishing directive: {key}")
            if key in settings and settings[key] != value:
                raise PublicationError("conflicting_directive", f"Conflicting values for {key}")
            settings[key] = value
    if override:
        unknown = set(override) - FIELDS - {"agent-instructions"}
        if unknown:
            raise PublicationError("unknown_directive", "Unknown sidecar publishing fields.")
        # Explicit sidecar precedence is recorded by the caller; never implicit.
        settings.update({key: value for key, value in override.items() if key != "agent-instructions"})
        free.extend(override.get("agent-instructions", []))
    for key in LIST_FIELDS:
        value = settings.get(key, [])
        if isinstance(value, str):
            value = next(csv.reader([value], skipinitialspace=True))
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise PublicationError("invalid_directive", f"{key} must contain text choices.")
        settings[key] = [item.strip() for item in value if item.strip()]
    settings.setdefault("application", "scientific-lecture")
    if settings["application"] not in PRESETS:
        raise PublicationError("unknown_preset", "Unknown publishing application preset.")
    if not settings["outputs"]:
        settings["outputs"] = ["html"] if settings["application"] == "research-website" else ["revealjs", "pptx"]
    if set(settings["outputs"]) - FORMATS:
        raise PublicationError("unknown_output", "Outputs are revealjs, pptx or html.")
    settings["outputs"] = list(dict.fromkeys(settings["outputs"]))
    if settings["application"] == "research-website" and settings["outputs"] != ["html"]:
        raise PublicationError("preset_output", "The website preset requires outputs :: html.")
    for key, expected in (("execution", "disabled"), ("deployment", "none")):
        if settings.setdefault(key, expected) != expected:
            raise PublicationError("forbidden_policy", f"Publishing requires {key}={expected}.")
    if settings.setdefault("visibility", "private") not in ("private", "public"):
        raise PublicationError("invalid_visibility", "Visibility is private or public.")
    for key in ("title", "audience", "emphasis", "duration", "depth", "interactive"):
        value = settings.get(key, "")
        if not isinstance(value, str) or len(value) > 1000 or "\x00" in value:
            raise PublicationError("invalid_directive", f"Invalid text for {key}.")
    for key in ("footer-text", "footer-link-text"):
        value = settings.get(key, "")
        if (not isinstance(value, str) or len(value) > 160
                or any(c in value for c in "\n\r\x00<>{}")):
            raise PublicationError("invalid_footer", "Footer labels must be short plain text.")
    url = settings.get("footer-url", "")
    if not isinstance(url, str):
        raise PublicationError("invalid_footer", "Footer URL must be an explicit HTTPS hyperlink.")
    if url:
        try:
            parsed = urlsplit(url)
        except ValueError as error:
            raise PublicationError("invalid_footer", "Malformed footer hyperlink.") from error
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or len(url) > 500 or any(c.isspace() or c in '<>\"{}' for c in url)):
            raise PublicationError("invalid_footer", "Footer URL must be an explicit HTTPS hyperlink.")
    if settings.setdefault("provenance-display", "inline") not in ("inline", "notes"):
        raise PublicationError("invalid_directive", "provenance-display is inline or notes.")
    for key in ("incremental", "supplementary-notes"):
        value = settings.get(key, False)
        if isinstance(value, str) and value.lower() in ("true", "false"):
            value = value.lower() == "true"
        if type(value) is not bool:
            raise PublicationError("invalid_directive", f"{key} must be true or false.")
        settings[key] = value
    return settings, free, heads


def content_text(text):
    lines, heads = structure(text)
    hidden = [item for item in heads if item["title"].casefold() == "wb_publish"
              or set(item["tags"]) & {"noexport", "private", "secret"}]
    for item in hidden:
        for index in range(item["start"], item["end"]):
            lines[index] = "\n"
    for line in lines:
        if re.match(r"^\s*#\+(include|call|bind|macro|setupfile):", line, re.I):
            raise PublicationError("unsupported_org", "Org include/call/bind/macro/setupfile needs explicit adaptation.")
    return "".join(lines), heads, hidden


def diagnostics(text):
    notes = []
    for number, line in enumerate(text.splitlines(), 1):
        if re.match(r"^\s*#\+(attr_[a-z]+|latex_header|html_head|options|results):", line, re.I):
            notes.append({"code": "org_export_option", "line": number,
                          "message": "Exporter-specific settings/results may differ; review the plan and output."})
        if re.match(r"^\s*#\+begin_(?!src|example|notes|quote|verse|center|export)[a-z]+", line, re.I):
            notes.append({"code": "org_custom_block", "line": number,
                          "message": "Custom Org block relies on Pandoc's mapping; review its output."})
    return notes
