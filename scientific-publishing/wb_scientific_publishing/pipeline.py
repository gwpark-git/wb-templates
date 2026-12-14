"""Source-located plans and non-computational Quarto publication packages."""
from __future__ import annotations

import base64
import copy
from html import escape
from html.parser import HTMLParser
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

from . import org, pandoc
from . import __version__
from .handoff import read_handoff
from .policy import PublicationError, Scope, canonical, command, digest, save_json, no_symlinks, load_json

SCHEMA = "wb.publication.v1"
TEMPLATES = Path(__file__).parent / "templates"


def _source_path(scope, identifier):
    prefix, sep, member = identifier.partition("/")
    if not sep or not re.fullmatch(r"root[0-9]+", prefix):
        raise PublicationError("invalid_source_id", "A source locator must use an operator root ID.")
    index = int(prefix[4:])
    if index >= len(scope.roots):
        raise PublicationError("missing_scope", "The plan needs the same ordered operator roots.")
    return scope.path(scope.roots[index] / member)


def _metadata_list(value):
    if value is None:
        return []
    if value.get("t") == "MetaList":
        return [pandoc.metadata_text(item) for item in value["c"]]
    return [pandoc.metadata_text(value)]


def _notebook_ast(data, quarto):
    notebook = json.loads(data)
    if notebook.get("nbformat") != 4:
        raise PublicationError("unsupported_notebook", "Only version4 notebooks are supported.")
    blocks, embedded = [], {}
    api = None
    for index, cell in enumerate(notebook.get("cells", [])):
        text = "".join(cell.get("source", []))
        if cell.get("cell_type") == "markdown":
            document = pandoc.safe_ast(pandoc.convert(quarto, text, "markdown+tex_math_dollars", "json"))
            api = document["pandoc-api-version"]
            blocks.extend(document["blocks"])
        elif cell.get("cell_type") == "code":
            blocks.append({"t": "CodeBlock", "c": [["", ["python"], []], text]})
            for output in cell.get("outputs", []):
                if output.get("output_type") == "error":
                    raise PublicationError("notebook_error", "Traceback outputs need explicit review before publication.")
                payload = output.get("data", {})
                if "image/png" in payload:
                    encoded = "".join(payload["image/png"])
                    raw = base64.b64decode(encoded, validate=True)
                    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) > 16 * 1024 * 1024:
                        raise PublicationError("invalid_notebook_image", "Invalid or oversize saved image.")
                    name = f"notebook-{index}-{digest(raw)[:12]}.png"
                    embedded[name] = raw
                    blocks.append({"t": "Para", "c": [{"t": "Image", "c":
                        [["", [], []], [{"t": "Str", "c": "Saved notebook output"}], [name, ""]]}]})
                elif "text/html" in payload or "application/javascript" in payload:
                    raise PublicationError("interactive_fallback_required",
                                           "Saved interactive notebook output needs a declared static alternative.")
                elif "text/plain" in payload:
                    blocks.append({"t": "CodeBlock", "c": [["", ["text"], []], "".join(payload["text/plain"])]})
                elif output.get("output_type") == "stream":
                    blocks.append({"t": "CodeBlock", "c": [["", ["text"], []], "".join(output.get("text", []))]})
    if api is None:
        api = pandoc.convert(quarto, "", "markdown", "json")["pandoc-api-version"]
    return {"pandoc-api-version": api, "meta": {}, "blocks": blocks}, embedded


def inspect_source(path, scope, quarto, override=None):
    path = scope.path(path)
    raw = scope.read(path)
    suffix = path.suffix.lower()
    embedded = {}
    if suffix == ".org":
        text = raw.decode("utf-8")
        settings, free, heads = org.parse_instructions(text, override)
        cleaned, heads, hidden = org.content_text(text)
        document = pandoc.convert(quarto, cleaned, "org", "json")
        header_targets = {}
        for block in document["blocks"]:
            if block.get("t") == "Header":
                header_targets.setdefault(pandoc.plain(block["c"][2]), []).append(block["c"][1][0])
        for node in pandoc.walk(document["blocks"]):
            if node.get("t") == "Span" and "spurious-link" in node["c"][0][1]:
                target = dict(node["c"][0][2]).get("target", "").lstrip("*")
                matches = header_targets.get(target, [])
                if len(matches) != 1:
                    raise PublicationError("unresolved_org_link", "Use an unambiguous heading or #CUSTOM_ID for Org internal links.")
                node["t"], node["c"] = "Link", [["", [], []], node["c"][1], ["#" + matches[0], ""]]
        document = pandoc.safe_ast(document)
    elif suffix in (".md", ".markdown", ".qmd"):
        settings, free, _ = org.parse_instructions("", override)
        text = raw.decode("utf-8")
        heads, hidden = [], []
        document = pandoc.safe_ast(pandoc.convert(quarto, text, "markdown+tex_math_dollars+citations", "json"))
    elif suffix == ".ipynb":
        settings, free, _ = org.parse_instructions("", override)
        heads, hidden = [], []
        document, embedded = _notebook_ast(raw, quarto)
    else:
        raise PublicationError("unsupported_source", "Use Org, Markdown or a version4 notebook.")
    sections, current = [], None
    candidates = [item for item in heads if not any(
        excluded["start"] <= item["start"] < excluded["end"] for excluded in hidden)]
    stack = []
    for block in document["blocks"]:
        if block["t"] == "Header":
            level, attr, inlines = block["c"]
            title = pandoc.plain(inlines)
            while stack and stack[-1][0] >= level:
                stack.pop()
            hierarchy = "/".join([entry[1] for entry in stack] + [title])
            stack.append((level, title))
            original = next((item for item in candidates if item["path"] == hierarchy), None)
            if original is None:
                original = next((item for item in candidates if item["title"] == title), {})
            current = {"title": title, "path": original.get("path", hierarchy),
                       "level": level, "line": original.get("line"),
                       "custom_id": original.get("custom_id", attr[0]), "blocks": []}
            sections.append(current)
        if current is None:
            current = {"title": "Introduction", "path": "Introduction",
                       "level": 1, "line": 1, "custom_id": "", "blocks": []}
            sections.append(current)
        current["blocks"].append(block)
    return {"source": scope.identify(path), "sha256": digest(raw), "kind": suffix,
            "diagnostics": org.diagnostics(cleaned) if suffix == ".org" else [],
            "settings": settings, "agent_instructions": free, "sections": sections,
            "hidden": [{"path": item["path"], "line": item["line"], "tags": item["tags"]}
                       for item in hidden],
            "metadata": document["meta"], "api": document["pandoc-api-version"],
            "_embedded": embedded}


def _selected(sections, includes, excludes, hidden):
    def matches(selector):
        return [item for item in sections if selector in (item["title"], item["path"], item["custom_id"])]
    for selector in includes:
        found = matches(selector)
        if len(found) > 1:
            raise PublicationError("ambiguous_heading", f"Use a complete heading path for: {selector}")
        if not found:
            if any(selector == item["path"] or item["path"].endswith("/" + selector) for item in hidden):
                raise PublicationError("private_selection", "A private/noexport heading cannot be selected.")
            raise PublicationError("missing_heading", f"Included heading not found: {selector}")
    for selector in excludes:
        if not matches(selector) and not any(
                selector == item["path"] or item["path"].endswith("/" + selector) for item in hidden):
            raise PublicationError("missing_heading", f"Excluded heading not found: {selector}")
    include_paths = [matches(selector)[0]["path"] for selector in includes]
    exclude_paths = [item["path"] for selector in excludes for item in matches(selector)]
    return [item for item in sections
            if (not include_paths or any(item["path"] == p or item["path"].startswith(p + "/")
                                         for p in include_paths))
            and not any(item["path"] == p or item["path"].startswith(p + "/") for p in exclude_paths)]


def _check_svg(raw):
    if b"<!ENTITY" in raw.upper():
        raise PublicationError("unsafe_svg", "SVG entity declarations are not accepted.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise PublicationError("invalid_svg", "Malformed SVG asset.") from exc
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1].lower() in ("script", "foreignobject"):
            raise PublicationError("unsafe_svg", "Active SVG content is not a static figure.")
        for key, value in node.attrib.items():
            key = key.rsplit("}", 1)[-1].lower()
            if key.startswith("on") or (key == "href" and not value.startswith("#")):
                raise PublicationError("unsafe_svg", "External/active SVG references are not accepted.")
            for target in re.findall(r"url\(([^)]*)\)", value, re.I):
                if not target.strip().strip("\"'").startswith("#"):
                    raise PublicationError("unsafe_svg", "External SVG style resources are not accepted.")
        if node.tag.rsplit("}", 1)[-1].lower() == "style":
            raise PublicationError("unsafe_svg", "SVG style elements need conversion to a static image.")


def _asset(scope, path, *, embedded=None):
    if embedded is None:
        path = scope.path(path)
        raw = scope.read(path)
        source = scope.identify(path)
        suffix = path.suffix.lower()
    else:
        raw = embedded
        source = "embedded/" + str(path)
        suffix = Path(path).suffix.lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".svg", ".pdf", ".html", ".csv", ".json", ".pptx"):
        raise PublicationError("unsupported_asset", "Unsupported publication asset type.")
    if suffix == ".svg":
        _check_svg(raw)
    item = {"id": digest(raw)[:16], "source": source, "sha256": digest(raw),
            "name": digest(raw)[:16] + suffix, "bytes": len(raw),
            "media_type": mimetypes.guess_type(str(path))[0] or "application/octet-stream"}
    if embedded is not None:
        item["inline_data"] = base64.b64encode(raw).decode()
    return item


def create_plan(source, scope, quarto, *, override=None, decisions=None, interactions=None):
    first = inspect_source(source, scope, quarto, override)
    settings = first["settings"]
    inspected = [first]
    source_path = scope.path(source)
    for member in settings["sources"]:
        inspected.append(inspect_source(source_path.parent / member, scope, quarto,
                                         {"application": settings["application"]}))
    all_sections = []
    hidden = []
    for document in inspected:
        hidden.extend(document["hidden"])
        for item in document["sections"]:
            item = copy.deepcopy(item)
            item["source"] = document["source"]
            item["source_sha256"] = document["sha256"]
            all_sections.append(item)
    chosen = _selected(all_sections, settings["include"], settings["exclude"], hidden)
    if not chosen:
        raise PublicationError("empty_publication", "No selected content remains.")
    assets = {}
    linked_sources = {}
    link_targets = {}
    for item in chosen:
        item["id"] = "section-" + digest(item["source"] + ":" + item["path"])[:12]
        link_targets[(item["source"], item["custom_id"])] = item["id"]
        for block in item["blocks"]:
            if block["t"] == "Header":
                block["c"][1][0] = item["id"]
                # Each selected heading begins a slide; nested material remains readable.
                block["c"][0] = 2
                break
    documents = {item["source"]: item for item in inspected}
    for item in chosen:
        original = _source_path(scope, item["source"])
        for node in pandoc.walk(item["blocks"]):
            if node.get("t") == "Image":
                target = unquote(node["c"][-1][0])
                if urlsplit(target).scheme or target.startswith("/"):
                    raise PublicationError("unsafe_asset", "Figures use relative, explicitly scoped paths.")
                embedded = documents[item["source"]]["_embedded"].get(target)
                asset = _asset(scope, original.parent / target) if embedded is None else _asset(
                    scope, target, embedded=embedded)
                assets[asset["name"]] = asset
                node["c"][-1][0] = "assets/" + asset["name"]
            elif node.get("t") == "Link":
                target = node["c"][-1][0]
                if target.startswith("#"):
                    dest = link_targets.get((item["source"], target[1:]))
                    if dest is None:
                        raise PublicationError("excluded_cross_reference", "A cross-reference targets unselected content.")
                    node["c"][-1][0] = "#" + dest
                elif not urlsplit(target).scheme and target:
                    linked = scope.path(original.parent / unquote(target.split("#")[0]))
                    raw = scope.read(linked)
                    if linked.suffix.lower() in (".org", ".md", ".markdown", ".qmd", ".ipynb"):
                        # One file can be linked at several distinct source sections.
                        fragment = target.partition("#")[2]
                        link_identity = scope.identify(linked) + ("#" + fragment if fragment else "")
                        identifier = "dependency-" + digest(link_identity)[:12]
                        linked_sources[identifier] = {"anchor": identifier, "id": scope.identify(linked),
                            "sha256": digest(raw), "kind": "linked-source", "original_fragment": fragment}
                        node["c"][-1][0] = "source-map.html#" + identifier
                    else:
                        asset = _asset(scope, linked)
                        assets[asset["name"]] = asset
                        node["c"][-1][0] = "assets/" + asset["name"]
    references = []
    cited = pandoc.cite_ids([item["blocks"] for item in chosen])
    bib_paths = [source_path.parent / member for member in settings["bibliography"]]
    for document in inspected:
        parent = _source_path(scope, document["source"]).parent
        bib_paths.extend(parent / member for member in _metadata_list(document["metadata"].get("bibliography")))
    for member in dict.fromkeys(bib_paths):
        path = scope.path(member)
        raw = scope.read(path)
        reader = "csljson" if path.suffix.lower() == ".json" else "biblatex"
        entries = pandoc.convert(quarto, raw.decode(), reader, "csljson")
        for entry in entries:
            if entry.get("id") in cited:
                existing = next((r for r in references if r["id"] == entry["id"]), None)
                if existing and existing != entry:
                    raise PublicationError("conflicting_citation", "A citation ID has conflicting bibliography entries.")
                if not existing: references.append(entry)
        asset = _asset(scope, path) if path.suffix.lower() == ".json" else {
            "source": scope.identify(path), "sha256": digest(raw), "bytes": len(raw), "role": "bibliography"}
        # Only selected CSL entries are packaged, not unrelated bibliography payloads.
        first.setdefault("bibliography_sources", []).append(asset)
    if set(cited) - {item["id"] for item in references}:
        raise PublicationError("missing_citation", "A selected citation has no declared bibliography entry.")
    interaction_items = []
    for declaration in interactions or []:
        if set(declaration) != {"section", "html", "static", "caption"}:
            raise PublicationError("invalid_interaction", "Interactions need section/html/static/caption.")
        matches = [item for item in chosen if declaration["section"] in (item["id"], item["path"], item["title"])]
        if len(matches) != 1:
            raise PublicationError("invalid_interaction", "Interaction section must identify one selected section.")
        html = _asset(scope, source_path.parent / declaration["html"])
        static = _asset(scope, source_path.parent / declaration["static"])
        if not html["name"].endswith(".html") or not static["name"].endswith((".png", ".jpg", ".jpeg", ".svg")):
            raise PublicationError("invalid_interaction", "Use a local HTML asset and a static image alternative.")
        assets[html["name"]], assets[static["name"]] = html, static
        interaction_items.append({"section_id": matches[0]["id"], "html": html["name"],
                                  "static": static["name"], "caption": declaration["caption"]})
    if settings.get("interactive") == "live":
        raise PublicationError("live_backend_not_supported", "Live computation requires a separate backend contract.")
    ref = settings.get("reference-pptx")
    if ref:
        asset = _asset(scope, source_path.parent / ref)
        assets[asset["name"]] = asset
        settings["reference-pptx-asset"] = asset["name"]
    source_records = [{"id": item["source"], "sha256": item["sha256"], "kind": item["kind"]}
                      for item in inspected]
    source_records.extend({"id": item["source"], "sha256": item["sha256"], "kind": "bibliography"}
                          for item in first.get("bibliography_sources", []))
    source_records.extend(linked_sources.values())
    handoffs, handoff_sources, seen_handoffs = [], [], set()
    for document in inspected:
        base = _source_path(scope, document["source"]).parent
        for member in document["settings"]["handoffs"]:
            selected = scope.path(base / member)
            if selected in seen_handoffs: continue
            seen_handoffs.add(selected)
            evidence, records = read_handoff(selected, scope)
            handoffs.append(evidence)
            handoff_sources.extend(records)
    source_records.extend(handoff_sources)
    # Retain file provenance and each distinct linked section of that file.
    source_records = list({(s["id"], s.get("anchor")):s for s in source_records}.values())
    free = [{"instruction": instruction, "resolution": (decisions or {}).get(instruction)}
            for document in inspected for instruction in document["agent_instructions"]]
    plan = {"schema": SCHEMA, "settings": settings,
            "title": settings.get("title") or pandoc.metadata_text(first["metadata"].get("title")) or "Scientific material",
            "sources": source_records, "sections": chosen, "assets": list(assets.values()),
            "references": references, "citations": cited,
            "interactive_handoffs": handoffs,
            "agent_instructions": free, "interactions": interaction_items,
            "instruction_override": override or {},
            "language": pandoc.metadata_text(first["metadata"].get("lang")) or "en",
            "author": pandoc.metadata_text(first["metadata"].get("author")),
            "subtitle": pandoc.metadata_text(first["metadata"].get("subtitle")),
            "transformations": [], "diagnostics": [{"source": doc["source"], **entry}
                for doc in inspected for entry in doc["diagnostics"]],
            "pandoc-api-version": first["api"]}
    for section in chosen:
        section["selected_blocks_sha256"] = digest(canonical(section["blocks"]))
    plan["content_sha256"] = digest(canonical(plan))
    return plan


def adapt_section(plan, section_id, markdown, reason, quarto):
    """Current agent's explicit, source-located adaptation, awaiting human review."""
    result = copy.deepcopy(plan)
    matches = [s for s in result["sections"] if s["id"] == section_id]
    if len(matches) != 1 or not reason.strip():
        raise PublicationError("invalid_adaptation", "Name one selected section and explain the adaptation.")
    blocks = pandoc.safe_ast(pandoc.convert(quarto, markdown, "markdown+tex_math_dollars+citations", "json"))["blocks"]
    if any(node.get("t") == "Image" for node in pandoc.walk(blocks)):
        raise PublicationError("adaptation_asset", "Add figures through scoped source planning first.")
    original = matches[0]
    heading = next((b for b in original["blocks"] if b["t"] == "Header"), None)
    original["blocks"] = ([heading] if heading else []) + blocks
    result["transformations"].append({"section_id": section_id, "actor": "current Workbench agent",
        "operation": "content adaptation", "reason": reason, "researcher_review": "required",
        "source": original["source"], "source_heading": original["path"]})
    result["content_sha256"] = digest(canonical({k: v for k, v in result.items() if k != "content_sha256"}))
    return result


def plan_preview(plan):
    lines = [f"# {plan['title']}", f"Preset: {plan['settings']['application']}",
             f"Outputs: {', '.join(plan['settings']['outputs'])}", "", "## Proposed content"]
    for index, section in enumerate(plan["sections"], 1):
        lines.append(f"{index}. {section['title']} — {section['source']} :: {section['path']} "
                     f"(line {section['line'] or 'not provided'})")
    lines.extend(["", "## Agent instructions"])
    lines.extend(f"- {item['instruction']} => {item['resolution'] or 'UNRESOLVED'}"
                 for item in plan["agent_instructions"])
    if plan.get("interactive_handoffs"):
        lines.extend(["", "## Completed interactive task evidence"])
        for item in plan["interactive_handoffs"]:
            lines.append(f"- {item['task_id']} / {item['operation']} — {item['source']}; review: {item['review']['record']}")
            lines.append("  Native scientific scope retained; figures are caller-bound to this task. No task is rerun.")
    lines.extend(["", "## Review", "- Scientific claims remain those of the selected source.",
                  "- Review selection and agent adaptations before use or release.",
                  f"- Assets: {len(plan['assets'])}; citations: {', '.join(plan['citations']) or 'none'}.",
                  "- Missing assets are blocking diagnostics during planning.",
                  "- Open scientific questions: no automatic scientific judgment was made."])
    return "\n".join(lines) + "\n"


def check_plan(plan, scope):
    """Edited plans are data; a digest is reproducibility evidence, not authority."""
    try:
        if plan["schema"] != SCHEMA or len(canonical(plan)) > 32 * 1024 * 1024:
            raise ValueError()
        settings, _, _ = org.parse_instructions("", {k: v for k, v in plan["settings"].items()
                                                    if k != "reference-pptx-asset"})
        if settings["execution"] != "disabled" or settings["deployment"] != "none":
            raise ValueError()
        sources = {item["id"]: item["sha256"] for item in plan["sources"]}
        for identifier, expected in sources.items():
            if digest(scope.read(_source_path(scope, identifier))) != expected:
                raise PublicationError("source_changed", "A source changed after planning; make a new plan.")
        for handoff in plan.get("interactive_handoffs", []):
            current, records = read_handoff(_source_path(scope, handoff["source"]), scope)
            if current != handoff or any(sources.get(r["id"]) != r["sha256"] for r in records):
                raise PublicationError("handoff_changed", "The plan must retain the captured task's native context and provenance.")
        for section in plan["sections"]:
            if sources.get(section["source"]) != section["source_sha256"] or not re.fullmatch(
                    r"section-[0-9a-f]{12}", section["id"]):
                raise ValueError()
            pandoc.safe_ast({"blocks": section["blocks"]})
            if digest(canonical(section["blocks"])) != section["selected_blocks_sha256"] and not any(
                    t.get("section_id") == section["id"] and t.get("reason") for t in plan["transformations"]):
                raise PublicationError("unrecorded_adaptation", "Record a source-located reason for changed content.")
        for asset in plan["assets"]:
            if not re.fullmatch(r"[0-9a-f]{16}\.(png|jpg|jpeg|svg|pdf|html|csv|json|pptx)", asset["name"]):
                raise ValueError()
            raw = (base64.b64decode(asset["inline_data"], validate=True) if "inline_data" in asset
                   else scope.read(_source_path(scope, asset["source"])))
            if digest(raw) != asset["sha256"] or asset["name"].split(".")[0] != digest(raw)[:16]:
                raise PublicationError("asset_changed", "An asset changed after planning.")
            if asset["name"].endswith(".svg"): _check_svg(raw)
        names = {item["name"] for item in plan["assets"]}
        for interaction in plan["interactions"]:
            if (interaction["html"] not in names or interaction["static"] not in names
                    or not interaction["html"].endswith(".html")
                    or not interaction["static"].endswith((".png", ".jpg", ".jpeg", ".svg"))):
                raise ValueError()
            caption = interaction["caption"]
            if not isinstance(caption, str) or len(caption) > 500 or any(c in caption for c in "\n\r[]{}<>`"):
                raise PublicationError("invalid_interaction", "Use a short plain-text interaction caption.")
        for node in pandoc.walk([s["blocks"] for s in plan["sections"]]):
            if node.get("t") == "Image" and node["c"][-1][0] not in {"assets/" + n for n in names}:
                raise ValueError()
        if not plan["sections"]: raise ValueError()
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, PublicationError): raise
        raise PublicationError("invalid_plan", "Malformed publication plan or unregistered dependency.") from exc


class _InteractiveCheck(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("src", "href", "action", "srcset") and value and not value.startswith(("#", "data:")):
                raise PublicationError("interactive_external_resource",
                                       "Client-side assets must be self-contained and backend-free.")
        if tag in ("iframe", "object", "embed", "form", "base"):
            raise PublicationError("interactive_external_resource", "Nested frames/forms are not supported.")


def _sandbox_html(raw):
    text = raw.decode("utf-8")
    _InteractiveCheck().feed(text)
    policy = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
              "img-src data:; connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'")
    return ("<!doctype html><meta charset='utf-8'><meta http-equiv='Content-Security-Policy' content=\""
            + escape(policy, quote=True) + "\">" + text).encode()


def _body(quarto, plan, sections):
    blocks = []
    page_ids = {s["id"] for s in sections}
    first_id = plan["sections"][0]["id"]
    for item in sections:
        selected_blocks = copy.deepcopy(item["blocks"])
        if plan["settings"]["application"] == "research-website":
            for block in selected_blocks:
                if block["t"] == "Header":
                    block["c"][0] = 1
                    break
            for node in pandoc.walk(selected_blocks):
                if node.get("t") == "Link" and node["c"][-1][0].startswith("#section-"):
                    dest = node["c"][-1][0][1:]
                    if dest not in page_ids:
                        node["c"][-1][0] = ("index" if dest == first_id else dest) + ".html#" + dest
        blocks.extend(selected_blocks)
        for interaction in plan["interactions"]:
            if interaction["section_id"] != item["id"]:
                continue
            frame = (f'<iframe title="{escape(interaction["caption"], quote=True)}" '
                     f'sandbox="allow-scripts" src="assets/{interaction["html"]}" '
                     'style="width:100%;height:390px;border:0"></iframe>')
            blocks.append({"t": "RawBlock", "c": ["markdown",
                '::: {.content-visible unless-format="pptx"}\n' + frame + "\n:::\n"
                '::: {.content-visible when-format="pptx"}\n'
                f'![{interaction["caption"]}](assets/{interaction["static"]})\n:::\n']})
        source_block = {"t": "Para", "c": [{"t":"Str","c":"Source:"},{"t":"Space"},
            {"t":"Link","c":[["",[],[]],[{"t":"Str","c":item['source'] + " · " + item['path']}],
                                  ["source-map.html#" + item['id'], ""]]}]}
        if plan["settings"].get("provenance-display") == "notes":
            notes = next((node for node in pandoc.walk(selected_blocks)
                          if node.get("t") == "Div" and "notes" in node["c"][0][1]), None)
            if notes is not None:
                notes["c"][1].append(source_block)
            else:
                blocks.append({"t":"Div", "c":[["",["notes"],[]],[source_block]]})
        else:
            blocks.append(source_block)
    document = {"pandoc-api-version": plan["pandoc-api-version"], "meta": {}, "blocks": blocks}
    return pandoc.convert(quarto, canonical(document), "json",
                          "markdown+tex_math_dollars+fenced_divs+bracketed_spans-raw_attribute")


def _frontmatter(metadata):
    # JSON is a YAML subset; source metadata never becomes executable options.
    return "---\n" + json.dumps(metadata, ensure_ascii=False, indent=2) + "\n---\n\n"


def _footer(settings):
    label, url = settings.get("footer-text", ""), settings.get("footer-url", "")
    if not label and not url: return None
    link = settings.get("footer-link-text") or url
    result = '<div class="wb-publication-footer"><span>' + escape(label) + '</span>'
    if url:
        result += '<a href="' + escape(url, quote=True) + '" target="_blank" rel="noopener noreferrer">' + escape(link) + '</a>'
    return result + '</div>'


def generate(plan, scope, quarto, output, *, appearance=None):
    check_plan(plan, scope)
    if any(not item.get("resolution") for item in plan["agent_instructions"]):
        raise PublicationError("agent_review_required", "Resolve each free-form publishing instruction in the plan.")
    if plan["settings"].get("execution") != "disabled" or plan["settings"].get("deployment") != "none":
        raise PublicationError("forbidden_policy", "Generation cannot grant execution or deployment.")
    for source in plan["sources"]:
        if digest(scope.read(_source_path(scope, source["id"]))) != source["sha256"]:
            raise PublicationError("source_changed", "A source changed after planning; make a new plan.")
    output = scope.output(output)
    project = output / "project"
    project.mkdir()
    (project / "assets").mkdir()
    for asset in plan["assets"]:
        raw = (base64.b64decode(asset["inline_data"]) if "inline_data" in asset
               else scope.read(_source_path(scope, asset["source"])))
        if digest(raw) != asset["sha256"]:
            raise PublicationError("asset_changed", "An asset changed after planning.")
        if asset["name"].endswith(".html"):
            raw = _sandbox_html(raw)
        (project / "assets" / asset["name"]).write_bytes(raw)
    if plan["references"]:
        save_json(project / "references.json", plan["references"])
    if appearance:
        if any(not re.fullmatch(r"#[0-9a-fA-F]{6}", appearance.get(key, "")) for key in ("accent", "highlight")):
            raise PublicationError("invalid_appearance", "Appearance colors must be six-digit hexadecimal values.")
    for name in ("scientific.scss", "website.css"):
        text = (TEMPLATES / name).read_text()
        if appearance:
            text = text.replace("#20536a", appearance["accent"]).replace("#d4aa72", appearance["highlight"])
        (project / name).write_text(text)
    source_html = ["<!doctype html><meta charset='utf-8'><title>Source provenance</title>",
                   "<h1>Selected source provenance</h1>"]
    for item in plan["sections"]:
        source_html.append(f'<section id="{item["id"]}"><h2>{escape(item["title"])}</h2>'
                           f'<p>{escape(item["source"])} :: {escape(item["path"])}</p>'
                           f'<p>Source SHA256: {item["source_sha256"]}</p>'
                           f'<p>Original line: {item["line"] or "not provided"}</p></section>')
    for item in plan["sources"]:
        if item.get("anchor"):
            source_html.append(f'<section id="{item["anchor"]}"><h2>Linked source</h2>'
                               f'<p>{escape(item["id"])} — SHA256: {escape(item["sha256"])}</p></section>')
    for item in plan.get("interactive_handoffs", []):
        source_html.append('<section><h2>Completed interactive task origin</h2>'
            f'<p>{escape(item["task_id"])} / {escape(item["operation"])}</p>'
            f'<p>Caller review: {escape(item["review"]["record"])}</p>'
            f'<pre>{escape(json.dumps(item["native_context"], ensure_ascii=False, indent=2))}</pre>'
            '<p>Figure derivation is caller-attested; publishing did not rerun this task.</p></section>')
    (project / "source-map.html").write_text("\n".join(source_html))
    (project / "publication-csp.html").write_text(
        '<meta http-equiv="Content-Security-Policy" content="frame-src \'self\' data: blob:; '
        'connect-src \'none\'; object-src \'none\'; base-uri \'self\'">')
    shared = {"title": plan["title"], "lang": plan.get("language", "en"),
              "execute": {"enabled": False, "eval": False, "echo": True, "cache": False, "freeze": True},
              "html-math-method": "mathml"}
    if plan["references"]:
        shared.update({"bibliography": "references.json", "citeproc": True})
    if plan.get("author"): shared["author"] = plan["author"]
    if plan.get("subtitle"): shared["subtitle"] = plan["subtitle"]
    if plan["settings"]["application"] == "research-website":
        pages = []
        for index, item in enumerate(plan["sections"]):
            filename = "index.qmd" if index == 0 else item["id"] + ".qmd"
            metadata = dict(shared, title=item["title"])
            metadata.pop("title")
            metadata["pagetitle"] = item["title"]
            (project / filename).write_text(_frontmatter(metadata) + _body(quarto, plan, [item]))
            pages.append({"href": filename, "text": item["title"]})
        config = {"project": {"type": "website", "output-dir": "_site",
                              "resources": ["assets/**", "source-map.html"]},
                  "website": {"title": plan["title"], "navbar": {"left": pages}},
                  "format": {"html": {"toc": True, "css": "website.css", "embed-resources": False}},
                  "execute": {"enabled": False, "eval": False, "freeze": True}}
        config["format"]["html"]["include-in-header"] = "publication-csp.html"
        (project / "_quarto.yml").write_text(json.dumps(config, indent=2))
    else:
        body = _body(quarto, plan, plan["sections"])
        formats = {}
        for target in plan["settings"]["outputs"]:
            if target == "revealjs":
                formats[target] = {"theme": ["default", "scientific.scss"], "slide-number": True,
                                   "output-file": "slides.html",
                                   "incremental": plan["settings"]["incremental"], "width": 1280,
                                   "height": 720, "embed-resources": True}
                formats[target]["include-in-header"] = "publication-csp.html"
                if footer := _footer(plan["settings"]): formats[target]["footer"] = footer
            elif target == "pptx":
                formats[target] = {"slide-level": 2}
                if plan["settings"].get("reference-pptx-asset"):
                    formats[target]["reference-doc"] = "assets/" + plan["settings"]["reference-pptx-asset"]
            else:
                formats[target] = {"output-file": "notes.html", "toc": True, "css": "website.css", "embed-resources": True,
                                   "include-in-header": "publication-csp.html"}
        metadata = dict(shared, format=formats)
        (project / "publication.qmd").write_text(_frontmatter(metadata) + body)
        (project / "_quarto.yml").write_text(json.dumps({
            "project": {"type": "default"}, "execute": {"enabled": False, "eval": False, "freeze": True}
        }, indent=2))
        if plan["settings"]["supplementary-notes"]:
            notes_meta = dict(shared, format={"html": {"toc": True, "css": "website.css", "include-in-header": "publication-csp.html"}})
            (project / "lecture-notes.qmd").write_text(_frontmatter(notes_meta) + body)
    save_json(output / "publication-plan.json", plan)
    for qmd in project.glob("*.qmd"):
        if any(token in qmd.read_text() for token in ("{{<", "{{%")):
            raise PublicationError("source_shortcode", "Shortcodes are not enabled in managed publication content.")
    (output / "PLAN.md").write_text(plan_preview(plan))
    save_json(output / "publication-manifest.json", {
        "schema": SCHEMA, "title": plan["title"], "source_refs": plan["sources"],
        "assets": [{key: value for key, value in item.items() if key != "inline_data"}
                   for item in plan["assets"]], "settings": plan["settings"],
        "generated_by": f"wb-scientific-publishing/{__version__}",
        "interactive_handoffs": plan.get("interactive_handoffs", []),
        "quarto_version": command([quarto, "--version"]).stdout.strip(),
        "pandoc_version": command([quarto, "pandoc", "--version"]).stdout.splitlines()[0],
        "appearance": appearance or {"source": "generic scientific template"},
        "content_sha256": digest(canonical(plan)), "execution": "disabled",
        "deployment": "none", "rendered": [],
        "generated_inputs": {p.relative_to(project).as_posix(): digest(p.read_bytes())
                             for p in sorted(project.rglob("*")) if p.is_file()},
        "template_sha256": {p.name: digest(p.read_bytes()) for p in sorted(TEMPLATES.iterdir()) if p.is_file()}})
    if plan.get("interactive_handoffs"):
        save_json(output / "interactive-handoffs.json", plan["interactive_handoffs"])
    (output / "BUILD.md").write_text(
        "# Publication package\n\nOriginal source locators/hashes are in publication-manifest.json.\n"
        "The readable QMD and selected assets are in project/. Computation is disabled.\n"
        "Use the recorded compatible Quarto version, then run:\n\n"
        "    quarto render project\n\nFor slides, select --to revealjs or --to pptx explicitly.\n")
    return output


def render(package, quarto, formats=None):
    package = no_symlinks(package)
    manifest = load_json(package / "publication-manifest.json")
    if manifest["execution"] != "disabled" or manifest["deployment"] != "none":
        raise PublicationError("forbidden_policy", "Only non-computational local rendering is supported.")
    requested = formats or manifest["settings"]["outputs"]
    if set(requested) - org.FORMATS:
        raise PublicationError("unknown_output", "Unknown output format.")
    logs, rendered = [], []
    project = package / "project"
    # Quarto executes filters/configuration before evaluating code; protect all
    # prepared inputs and reject unregistered files before invoking it.
    expected = manifest["generated_inputs"]
    for member, sha in expected.items():
        path = no_symlinks(project / member)
        if not path.is_relative_to(project) or not path.is_file() or digest(path.read_bytes()) != sha:
            raise PublicationError("project_changed", "Prepared inputs changed; regenerate from a reviewed plan.")
    for path in project.rglob("*"):
        no_symlinks(path)
        member = path.relative_to(project).as_posix()
        if path.is_file() and member not in expected and not (
                member.split("/")[0] in (".cache", ".quarto", "_site", "publication_files", "slides_files", "notes_files", "lecture-notes_files")
                or member in ("slides.html", "notes.html", "publication.pptx", "lecture-notes.html")):
            raise PublicationError("unregistered_project_input", "The project contains an unregistered input.")
    if command([quarto, "--version"]).stdout.strip() != manifest["quarto_version"]:
        raise PublicationError("tool_version_changed", "Use the recorded Quarto version or regenerate after reviewing the upgrade.")
    if manifest["settings"]["application"] == "research-website":
        if requested != ["html"]:
            raise PublicationError("preset_output", "The website preset renders html.")
        result = command([quarto, "render", ".", "--no-execute"], cwd=project)
        logs.append({"format": "html", "stdout": result.stdout, "stderr": result.stderr})
        rendered.extend(p.relative_to(project).as_posix() for p in sorted((project / "_site").glob("*.html"))
                        if p.name != "source-map.html")
    else:
        for target in requested:
            result = command([quarto, "render", "publication.qmd", "--to", target, "--no-execute"], cwd=project)
            logs.append({"format": target, "stdout": result.stdout, "stderr": result.stderr})
            rendered.append({"pptx": "publication.pptx", "revealjs": "slides.html", "html": "notes.html"}[target])
        if manifest["settings"]["supplementary-notes"]:
            result = command([quarto, "render", "lecture-notes.qmd", "--to", "html", "--no-execute"], cwd=project)
            logs.append({"format": "supplementary-html", "stdout": result.stdout, "stderr": result.stderr})
            rendered.append("lecture-notes.html")
    manifest["rendered"] = rendered
    save_json(package / "publication-manifest.json", manifest)
    save_json(package / "render-log.json", logs)
    return validate(package)


def validate(package):
    package = no_symlinks(package)
    manifest = load_json(package / "publication-manifest.json")
    plan = load_json(package / "publication-plan.json")
    project = package / "project"
    findings = []
    if digest(canonical(plan)) != manifest["content_sha256"]:
        findings.append({"code": "plan_changed"})
    expected_handoffs = plan.get("interactive_handoffs", [])
    if manifest.get("interactive_handoffs", []) != expected_handoffs:
        findings.append({"code": "interactive_provenance_changed"})
    if expected_handoffs:
        evidence = package / "interactive-handoffs.json"
        if not evidence.is_file() or load_json(evidence) != expected_handoffs:
            findings.append({"code": "interactive_provenance_changed"})
    for member, expected in manifest["generated_inputs"].items():
        path = no_symlinks(project / member)
        if not path.is_relative_to(project) or not path.is_file() or digest(path.read_bytes()) != expected:
            findings.append({"code": "input_changed", "path": member})
    outputs = []
    for member in manifest["rendered"]:
        path = no_symlinks(project / member)
        if not path.is_relative_to(project):
            raise PublicationError("invalid_package", "Output locator escapes the publication project.")
        if not path.is_file() or path.stat().st_size == 0:
            findings.append({"code": "missing_output", "path": member})
            continue
        item = {"path": member, "bytes": path.stat().st_size, "sha256": digest(path.read_bytes())}
        if path.suffix == ".pptx":
            with zipfile.ZipFile(path) as archive:
                slides = sorted(name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+.xml", name))
                item["slides"] = len(slides)
                xml = [ET.fromstring(archive.read(name)) for name in slides]
                text = "\n".join(" ".join(node.itertext()) for node in xml)
                math_ns = "http://schemas.openxmlformats.org/officeDocument/2006/math"
                item["math_objects"] = sum(len(node.findall(f".//{{{math_ns}}}oMath")) for node in xml)
                item["images"] = sum(len(node.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}pic")) for node in xml)
                item["speaker_notes"] = len([name for name in archive.namelist()
                    if re.fullmatch(r"ppt/notesSlides/notesSlide[0-9]+.xml", name)])
                if not slides:
                    findings.append({"code": "no_slides", "path": member})
                if math_count := pandoc.math_count([section["blocks"] for section in plan["sections"]]):
                    if item["math_objects"] < math_count:
                        findings.append({"code": "math_conversion", "path": member,
                                         "expected": math_count, "observed": item["math_objects"]})
                if "WB_PUBLISH" in text or "application ::" in text:
                    findings.append({"code": "instruction_leak", "path": member})
                if plan["interactions"] and item["images"] < len(plan["interactions"]):
                    findings.append({"code": "missing_static_alternative", "path": member})
        elif path.suffix == ".html":
            text = path.read_text()
            item["math_objects"] = text.count("<math")
            if "WB_PUBLISH" in text or "application ::" in text:
                findings.append({"code": "instruction_leak", "path": member})
            if "quarto-error" in text:
                findings.append({"code": "render_error", "path": member})
            link_report = _html_links(path, project)
            findings.extend({"code": "broken_local_link", "path": member, "target": link}
                            for link in link_report)
            if member.endswith("slides.html") or member in ("notes.html", "lecture-notes.html"):
                expected_math = pandoc.math_count([s["blocks"] for s in plan["sections"]])
                if item["math_objects"] < expected_math:
                    findings.append({"code": "math_conversion", "path": member,
                                     "expected": expected_math, "observed": item["math_objects"]})
            elif member.startswith("_site/"):
                section = next((s for i, s in enumerate(plan["sections"])
                                if path.name == ("index.html" if i == 0 else s["id"] + ".html")), None)
                if section and item["math_objects"] < pandoc.math_count(section["blocks"]):
                    findings.append({"code": "math_conversion", "path": member})
        outputs.append(item)
    if not outputs:
        findings.append({"code": "not_rendered", "message": "No render has been observed."})
    for log in json.loads((package / "render-log.json").read_text()) if (package / "render-log.json").exists() else []:
        if "citation" in log["stderr"].lower() and "not found" in log["stderr"].lower():
            findings.append({"code": "unresolved_citation", "format": log["format"]})
    report = {"schema": "wb.publication.validation.v1", "status": "PASS" if not findings else "FAIL",
              "findings": findings, "outputs": outputs,
              "source_files": len(manifest["source_refs"]), "selected_sections": len(plan["sections"]),
              "source_math_objects": pandoc.math_count([s["blocks"] for s in plan["sections"]]),
              "citation_ids": plan["citations"], "execution": "disabled", "deployment": "none",
              "limits": ["Structural/math-object checks are not a proof audit or visual-layout certification.",
                         "PPTX layout needs PowerPoint or LibreOffice review; no visual-equivalence claim.",
                         "Source interpretation and external release remain researcher decisions."]}
    save_json(package / "validation.json", report)
    return report


def _html_links(path, project):
    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.targets, self.ids = [], set()
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if attrs.get("id"): self.ids.add(attrs["id"])
            for key in ("src", "href", "poster"):
                if attrs.get(key): self.targets.append(attrs[key])
    parser = Links()
    parser.feed(path.read_text())
    missing = []
    for target in parser.targets:
        parsed = urlsplit(target)
        if parsed.scheme or target.startswith("//"): continue
        if not parsed.path:
            # Reveal's /slide routing and text fragments are not DOM IDs.
            if parsed.fragment and not parsed.fragment.startswith(("/", ":~:")) and unquote(parsed.fragment) not in parser.ids:
                missing.append(target)
            continue
        dest = Path(os.path.abspath(path.parent / unquote(parsed.path)))
        if not dest.is_relative_to(project) or not dest.exists():
            missing.append(target)
        elif parsed.fragment and dest.suffix == ".html" and not parsed.fragment.startswith("/"):
            other = Links()
            other.feed(dest.read_text())
            if unquote(parsed.fragment) not in other.ids: missing.append(target)
    return sorted(set(missing))
