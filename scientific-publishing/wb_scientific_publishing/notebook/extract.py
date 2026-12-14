"""Read-only nbformat 4 extraction. No imports from a notebook or kernel."""
from __future__ import annotations

import ast
import base64
from collections import Counter, defaultdict
from io import StringIO
from html.parser import HTMLParser
from urllib.parse import unquote_to_bytes
import xml.etree.ElementTree as ET
import json
import re
import tempfile
import tokenize
from pathlib import Path

from .. import pandoc
from . import conventions
from ..policy import PublicationError, canonical, command, digest

# Disable automatic front matter, citation resolution and TeX macro expansion.
# Keep literal HTML as a unit so the reader can quote it safely.
READER = ("markdown+tex_math_dollars+tex_math_single_backslash-yaml_metadata_block-pandoc_title_block"
          "-citations-smart-raw_tex-latex_macros-markdown_in_html_blocks"
          "-native_divs-native_spans-raw_attribute-fenced_divs-implicit_figures")
VIEW = "application/vnd.jupyter.widget-view+json"
STATE = "application/vnd.jupyter.widget-state+json"
ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
MAX_BLOB = 16 * 1024**2


def need(test, code, message):
    if not test:
        raise PublicationError(code, message)


def unique(items):
    result = {}
    for key, value in items:
        need(key not in result, "duplicate_key", "Duplicate JSON field.")
        result[key] = value
    return result


def decode(raw):
    """JSON snapshots with duplicate keys or nonfinite data are ambiguous."""
    try:
        data = json.loads(raw, object_pairs_hook=unique)
        canonical(data).encode()
        return data
    except PublicationError:
        raise
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PublicationError("invalid_json", "Use unambiguous finite UTF-8 JSON.") from error


def string(value):
    if isinstance(value, list) and all(isinstance(line, str) for line in value):
        value = "".join(value)
    need(isinstance(value, str) and "\0" not in value, "invalid_text", "Invalid Notebook text.")
    return value


def convert(quarto, text, source, target, *options, _workspace=None):
    """Use regular files for long Unicode documents and dense numeric paths.

    The CLI can exit successfully with an incomplete captured output stream.
    No project, metadata, filter or asset beside the input participates.
    """
    with tempfile.TemporaryDirectory(prefix="wb-notebook-structure-") as directory:
        root=Path(directory)
        (root/"in.txt").write_text(text,encoding="utf-8")
        command([quarto,"pandoc","--sandbox","--from",source,"--to",target,*options,
                 "--output",root/"out.txt",root/"in.txt"],cwd=_workspace or root)
        return (root/"out.txt").read_text(encoding="utf-8")


def markdown(text, quarto, workspace):
    return json.loads(convert(quarto,text,READER,"json",_workspace=workspace))


def marker(kind, text, blocks, language, researcher=""):
    """Markers describe intent only. They never prove dispatch, receipt or authorship."""
    if kind == "markdown":
        hints = []
        for b in blocks:
            node = b["ast"]
            if node["t"] == "RawBlock" and node["c"][0] == "html":
                explicit = re.fullmatch(r"<!--\s*#\s*request\s*:(.*?)-->", node["c"][1].strip(), re.I | re.S)
                if explicit:
                    return "request-comment", explicit[1].strip()[:140]
            if node["t"] == "Header":
                s = b["title"]
                if conventions.QUESTION.match(s) and conventions.alias(s.split()[0]):
                    return "query-heading", s[:140]
                if s and (len(s.split())==1 or s.split()[0].endswith(":")) and conventions.matches(s.split()[0].rstrip(":"),researcher):
                    hints.append(("heading", s[:140]))
            if node["t"] == "BlockQuote" and node["c"]:
                para = node["c"][0]
                if para["t"] in ("Plain", "Para"):
                    line = pandoc.plain(para["c"])
                    if re.match(r"^request(?:\s+\d+)?\s*:", line, re.I):
                        hints.append(("brief", line[:140]))
        return hints[0] if hints else ("none", "")
    if kind != "code" or language not in ("", "python", "python3") or text.lstrip().startswith("%%"):
        return "none", ""
    lines = []
    try:
        for tok in tokenize.generate_tokens(StringIO(text).readline):
            if tok.type == tokenize.COMMENT and not tok.line[:tok.start[1]].strip():
                lines.append(tok.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return "unparsed", ""
    for line in lines:
        if re.match(r"^#\s*request\s*:", line, re.I):
            return "request-comment", line.split(":", 1)[1].strip()[:140]
    if lines and text.lstrip().startswith(lines[0]):
        label = re.match(r"^#\s*([^\s:]+)\s*:",lines[0])
        if label and conventions.matches(label[1],researcher):
            return "annotation", lines[0][:140]
    return "none", ""


def surface(text):
    """Static dependency hints. No dynamic import, evaluation or path following."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return {"imports": [], "status": "unparsed"}
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name.split(".")[0] for a in node.names)
        if isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    return {"imports": sorted(imports), "status": "syntax-only"}


def image_blob(mime, value, assets):
    """Keep bounded saved raster bytes only. HTML/SVG/JS outputs are never replayed."""
    try:
        raw = base64.b64decode("".join(string(value).split()), validate=True)
    except (UnicodeError, ValueError) as error:
        raise PublicationError("invalid_image", "Malformed saved image.") from error
    png = mime == "image/png"
    need(0 < len(raw) <= MAX_BLOB and
         (raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[12:16] == b"IHDR" and raw[-8:-4] == b"IEND"
          if png else raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9")),
         "invalid_image", "Invalid or oversized saved raster.")
    name = "saved-" + digest(raw) + (".png" if png else ".jpg")
    assets[name] = raw
    return name


def _static_svg(raw):
    """Rebuild only passive, self-contained diagram primitives in an image context."""
    from ..pipeline import _check_svg
    if len(raw)>1024**2 or b"\0" in raw or b"<!" in raw or b"<?" in raw:
        raise ValueError
    root=ET.fromstring(raw.decode("utf-8"))
    ns="{http://www.w3.org/2000/svg}"
    if root.tag!=ns+"svg":
        raise ValueError
    _check_svg(raw)
    tags=set("g rect path circle ellipse line polyline polygon text tspan title desc".split())
    attrs=set(("x y x1 y1 x2 y2 dx dy width height viewBox rx ry r cx cy d points "
               "fill fill-opacity stroke stroke-opacity opacity stroke-width stroke-linecap "
               "stroke-linejoin stroke-dasharray font-size font-weight font-family text-anchor").split())
    todo=[(root,0)]
    count=0
    while todo:
        item,level=todo.pop()
        count+=1
        if count>4096 or level>32 or (level and (not item.tag.startswith(ns) or item.tag[len(ns):] not in tags)):
            raise ValueError
        item.tag=item.tag[len(ns):]
        for key,value in item.attrib.items():
            if key not in attrs or not re.fullmatch(r"[a-zA-Z0-9 #.,%+\-]+",value):
                raise ValueError
        todo.extend((child,level+1) for child in item)
    for key in ("width","height"):
        if key in root.attrib and not re.fullmatch(r"[1-9]\d{0,3}(?:\.\d+)?(?:px|%)?",root.attrib[key]):
            raise ValueError
    root.set("xmlns",ns[1:-1])
    return ET.tostring(root,encoding="utf-8")


class _ImageTag(HTMLParser):
    """Extract attributes only. No source tag is copied into the product."""
    def handle_starttag(self,tag,attrs):
        if tag=="img" and len(dict(attrs))==len(attrs):
            self.attrs=dict(attrs)


def embedded_picture(source, assets, *, markup=False):
    """Select a bounded Markdown data image. No external path is ever opened."""
    alt=""
    try:
        if markup:
            if not re.fullmatch(r"<img\s+[^<>]+>",source.strip(),re.I):
                return None
            parser=_ImageTag()
            parser.feed(source.strip())
            parser.close()
            attrs=getattr(parser,"attrs",{})
            if attrs.keys()-{"src","width","height","alt","title"}:
                return None
            alt=" ".join((attrs.get("alt") or "").split())[:512]
            source=attrs.get("src") or ""
        head,_,value=source.partition(",")
        kind=re.fullmatch(r"data:image/(svg\+xml|png|jpeg)(?:;charset=utf-8)?(;base64)?",head,re.I)
        if not kind or not value or len(value)>MAX_BLOB*2:
            return None
        mime=kind[1].lower()
        if mime=="svg+xml":
            raw=base64.b64decode(value,validate=True) if kind[2] else unquote_to_bytes(value)
            raw=_static_svg(raw)
            name="saved-"+digest(raw)+".svg"
            assets[name]=raw
        elif kind[2]:
            name=image_blob("image/"+mime,value,assets)
        else:
            return None
        return name,alt
    except (ValueError,ET.ParseError,PublicationError,UnicodeError,RecursionError):
        return None


def output_record(output, widget_state, assets):
    need(isinstance(output, dict), "invalid_output", "Expected an output object.")
    kind = output.get("output_type")
    data = output.get("data", {})
    need(isinstance(data, dict), "invalid_output", "Expected a MIME bundle.")
    out = dict(type=kind, mime=sorted(data), sha256=digest(canonical(output)))
    if kind == "error":
        out.update(status="error-withheld", error=str(output.get("ename", "error"))[:64])
    elif kind == "stream":
        out.update(status="text", stream=output.get("name"), text=string(output["text"]))
    elif kind in ("execute_result", "display_data", "update_display_data"):
        for mime in ("image/png", "image/jpeg"):
            if mime in data:
                out["asset"] = image_blob(mime, data[mime], assets)
                break
        if "text/plain" in data:
            out["text"] = string(data["text/plain"])
        if VIEW in data:
            model = data[VIEW].get("model_id") if isinstance(data[VIEW], dict) else None
            need(isinstance(model, str) and bool(model), "invalid_widget", "Missing widget model ID.")
            out.update(model=model, view_state="model-present" if model in widget_state else "view-only")
        active = sorted(set(data) - {"text/plain", "image/png", "image/jpeg"})
        out.update(status="fallback" if active else "saved" if data else "empty", withheld=active)
    else:
        out["status"] = "unsupported"
    return out


def _blocks(cid, source, kind, quarto, workspace):
    """AST boundaries, never character offsets. Identifier survives independent reordering."""
    if kind == "markdown":
        parsed = markdown(source, quarto, workspace)
        nodes, api = parsed["blocks"], parsed["pandoc-api-version"]
    else:
        nodes = [{"t":"CodeBlock", "c":[["",[],[]],source]}]
        api = None
    from .equations import bind
    blocks, seen = [], Counter()
    for node,displays in bind(nodes,cid):
        key = digest(canonical([cid, node]))
        seen[key] += 1
        bid = "b-" + key[:16] + "-" + str(seen[key])
        row = dict(id=bid, type=node["t"], ast=node,
                   math=pandoc.math_count([node]))
        if displays:
            row["displays"]=displays
        if node["t"] == "Header":
            level, attr, inlines = node["c"]
            row.update(level=level, fragment=attr[0], title=pandoc.plain(inlines))
        blocks.append(row)
    return blocks, api


def extract(scope, source, quarto, records=None, *, researcher=""):
    # Reuse Quarto's temporary tool cache within this extraction only.
    with tempfile.TemporaryDirectory(prefix="wb-notebook-parse-") as work:
        return _inventory(scope,source,quarto,records,Path(work),researcher)


def _inventory(scope, source, quarto, records, workspace, researcher=""):
    need(not researcher or conventions.alias(researcher), "invalid_alias", "Use a short researcher tag or automatic recognition.")
    raw = scope.read(source)
    notebook = decode(raw)
    need(isinstance(notebook, dict) and notebook.get("nbformat") == 4 and
         isinstance(notebook.get("cells"), list) and isinstance(notebook.get("metadata", {}), dict),
         "invalid_notebook", "Expected a saved nbformat 4 notebook.")
    meta = notebook.get("metadata", {})
    language = str(meta.get("language_info", {}).get("name", meta.get("kernelspec", {}).get("language", ""))).lower()
    widget = meta.get("widgets", {}).get(STATE, {})
    models = widget.get("state", {})
    need(isinstance(models, dict), "invalid_widget", "Widget state must be an object.")
    assets, cells, seen, api = {}, {}, Counter(), None
    for number, item in enumerate(notebook["cells"], 1):
        need(isinstance(item, dict), "invalid_cell", "Expected a cell.")
        kind = item.get("cell_type")
        need(kind in ("markdown","code","raw"), "invalid_cell", "Unsupported cell type.")
        text = string(item["source"])
        key = digest(canonical([kind,text]))[:18]
        seen[key] += 1
        cid = item.get("id", "anon-" + key + "-" + str(seen[key]))
        need(isinstance(cid,str) and ID.fullmatch(cid) and cid not in cells,
             "invalid_cell_id", "Duplicate or invalid cell ID.")
        outputs = item.get("outputs", [])
        execution = item.get("execution_count")
        need(isinstance(outputs, list) and (execution is None or
             type(execution) is int and execution >= 0), "invalid_cell", "Invalid execution metadata.")
        wbmeta = item.get("metadata",{}).get("wb",{})
        rule = isinstance(wbmeta,dict) and "rule" in wbmeta
        original = text
        if rule:
            text, cues, outputs = "", [], []
        else:
            text, cues = conventions.read_cues(kind,original,language)
        need(len(cues)<=128 and all(len(c["text"])<=1600 for c in cues),
             "doc_limit","Use short editorial notes.")
        if text.strip() or outputs:
            blocks, parser_api = _blocks(cid, text, kind, quarto, workspace)
            api = parser_api or api
        else:
            blocks = []
        mark, hint = marker(kind, text, blocks, language, researcher)
        attachments = {}
        for name, bundle in ({} if rule else item.get("attachments", {})).items():
            for mime in ("image/png","image/jpeg"):
                if mime in bundle:
                    attachments[name] = image_blob(mime, bundle[mime], assets)
                    break
        row = dict(id=cid, stable="id" in item, number=number, kind=kind, source=text,
                   sha256=digest(original), cell_digest=digest(canonical(item)), execution=execution,
                   source_bytes=len(original.encode()), transformed=original!=text, rule_withheld=rule, directives=cues,
                   blocks=blocks, outputs=[output_record(o, models, assets) for o in outputs],
                   attachments=attachments, marker=mark, hint=hint, query="none",
                   events=[], answers=[], revision=None)
        if mark in ("request-comment", "query-heading"):
            row["query"] = "marked"
        elif mark in ("annotation", "heading", "brief"):
            row["query"] = "candidate"
        if kind == "code" and language in ("","python","python3") and text.strip():
            row["dependencies"] = surface(text)
        cells[cid] = row
    from .equations import validate
    validate(cells)
    if not api:
        api = markdown("", quarto, workspace)["pandoc-api-version"]
    result = dict(schema="wb.notebook.inventory.v1", notebook=digest(raw), language=language, api=api,
                  cells=cells, history=[], records=None, researcher=researcher,
                  cues=conventions.attach_cues(cells), widgets=dict(
                      models=len(models), sha256=digest(canonical(widget)) if widget else None),
                  _assets=assets, _state=widget)
    if records:
        raw_events = scope.read(records)
        _match(result, decode(raw_events))
        result["records"] = digest(raw_events)
    return result


def _match(inventory, packet):
    """Match reviewed projections. This checks consistency, never the signer's authority."""
    need(isinstance(packet, dict) and set(packet) == {"schema","notebook","events","revisions"}
         and packet["schema"] == "wb.notebook.events.v1" and isinstance(packet["events"], list)
         and isinstance(packet["revisions"], list) and packet["notebook"] == inventory["notebook"],
         "wrong_edition", "Supply the projection for this exact input edition.")
    cells = inventory["cells"]
    reverse = defaultdict(list)
    for cell in cells.values():
        if not cell.get("rule_withheld"):
            reverse[(cell["kind"],cell["sha256"],cell.get("source_bytes",len(cell["source"].encode())))].append(cell)
    seen, turns = {}, set()
    for seq, event in enumerate(packet["events"], 1):
        need(isinstance(event,dict) and set(event) == {"operation","turn","session","state","request","result"}
             and all(isinstance(event[k],str) and event[k].strip() for k in ("operation","session","turn"))
             and event["operation"] not in seen and event["turn"] not in turns,
             "duplicate_or_invalid_event", "A request needs a unique operation and turn.")
        req, outcome = event["request"], event["result"]
        op = event["operation"]
        need(isinstance(req,dict) and req.get("schema") == "wb.jupyter.cell-request.v2"
             and req.get("edit_id") == op and req.get("cell_type") in ("markdown","code")
             and isinstance(req.get("cell_id"), str) and ID.fullmatch(req["cell_id"])
             and isinstance(req.get("notebook_ref"),str) and req["notebook_ref"].strip()
             and isinstance(req.get("source"),str) and digest(req["source"]) == req.get("base_sha256")
             and req.get("placement") in ("below","card","replace")
             and isinstance(req.get("instruction"), str), "invalid_request", "Incomplete request identity.")
        target = cells.get(req["cell_id"])
        target_state = ("absent" if not target else "unkeyed" if not target["stable"] else
                        "current" if not target.get("rule_withheld") and (req["cell_type"],req["base_sha256"]) == (target["kind"],target["sha256"])
                        else "different-revision")
        item = dict(sequence=seq, operation=op, turn=event["turn"], session=event["session"],
                    notebook_ref=req["notebook_ref"], target=req["cell_id"], base=req["base_sha256"],
                    target_state=target_state, state=event["state"], instruction=req["instruction"],
                    placement=req["placement"], result=outcome, match="no-result", saved=None)
        if event["state"] == "completed":
            need(isinstance(outcome,dict) and set(outcome) == {"kind","sha256","bytes"}
                 and outcome["kind"] in ("markdown","code","clarification","commentary")
                 and isinstance(outcome["sha256"],str) and SHA.fullmatch(outcome["sha256"])
                 and type(outcome["bytes"]) is int and outcome["bytes"] > 0,
                 "invalid_result", "A complete result needs a typed content digest and size.")
            if outcome["kind"] in ("markdown","code"):
                matches = reverse[(outcome["kind"],outcome["sha256"],outcome["bytes"])]
                if len(matches) == 1:
                    item.update(match="exact-source", saved=matches[0]["id"])
                    matches[0]["answers"].append(seq)
                else:
                    item["match"] = "ambiguous" if matches else "not-in-snapshot"
            else:
                item["match"] = "non-cell"
        else:
            need(event["state"] in ("failed","interrupted") and outcome is None,
                 "invalid_result", "Unsettled or conflicting outcome.")
        if target_state == "current":
            target["query"] = "recorded"
            target["events"].append(seq)
        inventory["history"].append(item)
        seen[op] = item
        turns.add(event["turn"])

    for revision in packet["revisions"]:
        need(isinstance(revision,dict) and set(revision) == {"operation","cell","path","evidence"},
             "revision", "Expected an explicit revision path.")
        record, cell = seen.get(revision["operation"]), cells.get(revision["cell"])
        path, evidence = revision["path"], revision["evidence"]
        need(record and cell and cell["stable"] and not cell["revision"] and
             record["match"] == "not-in-snapshot" and record["result"]["kind"] == cell["kind"]
             and isinstance(path,list) and len(path) >= 2 and len(set(path)) == len(path)
             and all(isinstance(x,str) and SHA.fullmatch(x) for x in path)
             and path[0] == record["result"]["sha256"] and path[-1] == cell["sha256"]
             and isinstance(evidence,list) and len(evidence) == len(path)-1
             and all(isinstance(x,str) and x.strip() for x in evidence),
             "revision", "Broken link between result, revision receipts and current cell.")
        record.update(match="documented-revision", saved=cell["id"])
        cell["revision"] = revision
        cell["answers"].append(record["sequence"])


def portable(inventory):
    return {k:v for k,v in inventory.items() if not k.startswith("_")}


def outline(inventory, previous=None):
    """Small semantic exchange. Source blocks and operator details remain private."""
    cells = []
    for cell in inventory["cells"].values():
        if not cell["blocks"] and not cell["outputs"]:
            continue
        heads = [{k:b[k] for k in ("id","level","title")} for b in cell["blocks"] if b["type"]=="Header"]
        cells.append(dict(id=cell["id"], number=cell["number"], kind=cell["kind"], query=cell["query"],
                          headings=heads, blocks=len(cell["blocks"]), incoming=cell["answers"], requests=cell["events"],
                          outputs=[o["status"] for o in cell["outputs"]]))
    brief = dict(schema="wb.notebook.outline.v1", notebook=inventory["notebook"],
                 records=inventory["records"], cells=cells, cues=inventory.get("cues",[]))
    if previous is not None:
        need(previous.get("schema") == inventory["schema"] and isinstance(previous.get("cells"),dict),
             "previous", "Select an earlier inventory.")
        before, now = previous["cells"], inventory["cells"]
        brief["changes"] = {
            "added":[i for i in now if i not in before],
            "removed":[i for i in before if i not in now],
            "modified":[i for i in now if i in before and now[i]["cell_digest"]!=before[i]["cell_digest"]],
            "moved":[i for i in now if i in before and now[i]["number"]!=before[i]["number"]],
            "records_changed":inventory["records"] != previous["records"],
            "state_changed":inventory["widgets"] != previous["widgets"],
            "notebook_changed":inventory["notebook"] != previous["notebook"]}
    return brief

