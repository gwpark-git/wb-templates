"""Pandoc AST and safe static publication transformations."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from .policy import PublicationError, command


def convert(quarto, text, source, target):
    result = command([quarto, "pandoc", "--from", source, "--to", target], input_text=text)
    return json.loads(result.stdout) if target in ("json", "csljson") else result.stdout


def walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def plain(inlines):
    parts = []
    for item in inlines:
        kind, content = item.get("t"), item.get("c")
        if kind == "Str": parts.append(content)
        elif kind in ("Space", "SoftBreak", "LineBreak"): parts.append(" ")
        elif kind in ("Code", "Math"): parts.append(content[-1])
        elif kind in ("Emph", "Strong", "Strikeout", "SmallCaps"): parts.append(plain(content))
        elif kind in ("Link", "Image", "Span"): parts.append(plain(content[1]))
    return "".join(parts)


def safe_ast(document):
    """Reject active/raw source features rather than silently executing/dropping."""
    for node in walk(document["blocks"]):
        kind, value = node.get("t"), node.get("c")
        if kind in ("RawBlock", "RawInline"):
            raise PublicationError("unsupported_raw", "Raw source markup needs a declared publication alternative.")
        if kind == "CodeBlock":
            ident, classes, attributes = value[0]
            if any("{" in item or "}" in item for item in classes):
                raise PublicationError("executable_fence", "Executable code fences are not publication inputs.")
            node["c"][0] = [ident, [x for x in classes if x not in ("cell", "code-cell")], []]
        if kind == "Str" and ("{{<" in value or "{{%" in value):
            raise PublicationError("source_shortcode", "Source Quarto shortcodes are not adopted as instructions.")
        if kind in ("Link", "Image"):
            target = value[-1][0]
            scheme = urlsplit(target).scheme
            if scheme and scheme not in ("https", "http", "mailto"):
                raise PublicationError("unsafe_link", "Unsupported URI scheme in source content.")
            if kind == "Image" and scheme:
                raise PublicationError("remote_asset", "Images must be explicit local dependencies.")
        if kind in ("Header", "Div", "Span", "Image", "Figure", "Table", "Link"):
            attr = value[1] if kind == "Header" else value[0]
            if isinstance(attr, list) and len(attr) == 3:
                if any(key.lower() not in ("width", "height", "tag-name")
                       for key, _ in attr[2]):
                    raise PublicationError("unsafe_attribute", "Active source attributes are not adopted.")
                if any(not all(char.isalnum() or char in "_-" for char in name)
                       for name in attr[1]):
                    raise PublicationError("unsafe_attribute", "Use plain static attribute classes.")
    return document


def math_count(blocks):
    return sum(node.get("t") == "Math" for node in walk(blocks))


def cite_ids(blocks):
    return sorted({cite["citationId"] for node in walk(blocks) if node.get("t") == "Cite"
                   for cite in node["c"][0]})


def metadata_text(value):
    if not value: return ""
    if value["t"] == "MetaString": return value["c"]
    if value["t"] == "MetaInlines": return plain(value["c"])
    return ""
