"""Turn a checked reading plan into inert Markdown, scoped assets and Quarto HTML."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .. import pandoc, __version__
from ..policy import canonical, digest
from .extract import convert, need, embedded_picture
import base64
from .plan import anchor
from .registers import Indexes, plain

TEMPLATES = Path(__file__).parent.parent / "templates"
TITLES = {"chronicle":"Interaction record","theory":"Theoretical development",
          "computation":"Computational research","learning":"Interactive learning",
          "demonstration":"Research demonstration"}
WRITER = "markdown+pipe_tables-simple_tables-multiline_tables-grid_tables-smart-raw_tex"
# Markdown readback stays inert. Only generated fragments may use raw HTML.
PROTECTED = re.compile(r"\{\{[<%]|<\?php|<%[=-]?", re.I)
PUBLIC_RISK = re.compile(
    r"(?i)(?:\bfile:|/Users/|/home/|/var/|/tmp/|[A-Z]:[\\/]|\.{2}/|"
    r"\b(?:token|secret|password|credential|private[_ -]?key|authorization|api[_ -]?key)\b|"
    r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b|"
    r"sk-[\w-]{10,}|BEGIN [^<\n]{0,40}KEY|https?://\S+[?@]|@[\w-]+\.)")


def html(value):
    """Emit only caller-composed HTML. Use escaped strings for all source-supplied values."""
    # A dynamically long fence keeps literal text inside the raw block.
    fence = "~" * max(4, 1 + max(map(len, re.findall(r"~+", value)), default=0))
    return {"t":"RawBlock","c":["markdown","\n"+fence+"{=html}\n"+value+"\n"+fence+"\n"]}


def pre(text, css=""):
    return '<pre class="'+css+'"><code>'+escape(text)+'</code></pre>'


def disclosure(title, body):
    return '<details><summary>'+escape(title)+'</summary>'+body+'</details>'


def _link(target):
    url = urlsplit(target)
    return (url.scheme=="https" and url.netloc and not url.username and not url.password and
            not re.search(r'[\s\\<>"\x00-\x1f]',target))


def release_guard(inv, plan, resolved, released, visibility, panels, view):
    """Narrow static allow-list. A record is an operator attestation, never consent."""
    need(isinstance(released,dict) and set(released)=={"schema","notebook","plan","markdown","review"}
         and released["schema"]=="wb.notebook.release.v1" and isinstance(released["review"],str)
         and released["review"].strip() and released["notebook"] == inv["notebook"]
         and released["plan"] == digest(canonical(plan)) and plan["coverage"]=="selection"
         and plan["purpose"]=="demonstration" and view=="static" and not panels
         and not inv["history"] and not any(visibility.values()), "release",
         "A public candidate requires an exact, reviewed, static Markdown selection with all disclosures off.")
    chosen = []
    prose = [plan["title"], plan["introduction"]]
    for section, parts in resolved:
        prose.extend([section["title"],section.get("lead","")])
        for piece, cell, _ in parts:
            need(set(piece)=={"cell"} and cell["kind"]=="markdown" and cell["query"]=="none"
                 and not cell["outputs"] and not cell["attachments"]
                 and not any(n.get("t") in ("Image","RawInline","RawBlock","CodeBlock")
                             for n in pandoc.walk(cell["blocks"])), "release", "Only reviewed prose cells qualify.")
            chosen.append(cell["sha256"])
            prose.append(cell["source"])
    need(chosen==released["markdown"] and not PUBLIC_RISK.search("\n".join(prose)),
         "release", "The release list or a disclosure check failed.")


def _sanitize(node, cell, targets, assets, warnings, show_code, pictures):
    """Neutralize raw content, code attributes, URI paths and unselected images."""
    node = deepcopy(node)
    generated = set()
    for entry in pandoc.walk(node):
        if id(entry) in generated:
            continue
        kind, data = entry.get("t"), entry.get("c")
        if kind == "CodeBlock" and not show_code:
            entry.update(t="Para",c=[{"t":"Str","c":"[Code block hidden]"}])
        elif kind in ("RawBlock","RawInline") and data[0]=="html" and re.match(r"\s*<img\s",data[1],re.I):
            saved=embedded_picture(data[1],pictures,markup=True)
            if saved:
                name,alt=saved
                assets.add(name)
                replacement=dict(t="Image",c=[["",[],[]],[dict(t="Str",c=alt)],["assets/"+name,""]])
            else:
                warnings.append("Unsupported image withheld")
                replacement=dict(t="Str",c="[Image withheld]")
            if kind=="RawBlock":
                generated.add(id(replacement))
                entry.update(t="Para",c=[replacement])
            else:
                entry.update(replacement)
        elif kind in ("RawBlock","RawInline"):
            entry.update(t="CodeBlock" if kind=="RawBlock" else "Code", c=[["",[],[]],data[1]])
            warnings.append("Markup quoted as text")
        elif kind in ("CodeBlock","Code"):
            data[0] = ["",[],[]]
        elif kind=="Math":
            need(not re.search(r"\\(?:input|include|includegraphics|write|html\w*|href|url|require|def|gdef|newcommand)\b",data[1]),
                 "unsafe_math", "Use a self-contained mathematical expression.")
        elif kind in ("Link","Image"):
            data[0] = ["",[],[]]
            target = data[-1][0]
            data[-1][1] = ""
            if kind=="Image" and target.startswith("data:") and (saved:=embedded_picture(target,pictures)):
                assets.add(saved[0])
                data[-1][0]="assets/"+saved[0]
            elif kind=="Image" and target.startswith("attachment:") and target[11:] in cell["attachments"]:
                name = cell["attachments"][target[11:]]
                assets.add(name)
                data[-1][0] = "assets/"+name
            elif kind=="Link" and target.startswith("#") and (
                    len(targets.get((cell["id"], target[1:]), []))==1 or len(targets.get(target[1:],[]))==1):
                local = targets.get((cell["id"],target[1:]),[])
                data[-1][0] = "#"+(local if len(local)==1 else targets[target[1:]])[0]
            elif kind=="Link" and _link(target):
                pass
            else:
                warnings.append("Unselected image or unresolved link withheld")
                entry.update(t="Span", c=[["",[],[]],data[1]+[{"t":"Str","c":" [target omitted]"}]])
        elif kind=="Header":
            if entry is not node:
                entry.update(t="Para",c=[{"t":"Strong","c":data[2]}])
                warnings.append("Nested heading retained as emphasis")
            else:
                data[1] = ["",[],[]]
        elif kind in ("Div","Span","Table","Figure"):
            data[0] = ["",[],[]]
    return node


def _heading(level, label, sid):
    return {"t":"Header","c":[level,[sid,[],[]],[{"t":"Str","c":label}]]}


def _evidence(cell, inv, visible, whole):
    if not visible["queries"] or cell["query"]=="none":
        return ""
    # Show exact source even when the ordinary composer transformed its comments.
    state = {"recorded":"Recorded request", "marked":"Explicit marker · sending unverified",
             "candidate":"Possible request · no matched submission",
             "editorial":"Editorial question · no matched submission"}[cell["query"]]
    parts = ['<div class="question"><strong>'+state+'</strong>']
    if not whole or (not visible["code"] and cell["kind"]=="markdown" and
                     any(x.get("t")=="CodeBlock" for x in pandoc.walk(cell["blocks"]))):
        return parts[0]+"<p>Excerpt only. Full source and instructions withheld.</p></div>"
    if cell["kind"]=="code":
        comments_only = all(not line.strip() or line.lstrip().startswith("#") for line in cell["source"].splitlines())
        if visible["code"] or comments_only:
            parts.append(pre(cell["source"],"query-source"))
        else:
            parts.append("<p>Mixed code and comments hidden.</p>")
    else:
        parts.append(disclosure("Reading text without documentation cues" if cell.get("transformed") else "Exact saved source",pre(cell["source"],"query-source")))
    for seq in cell["events"]:
        if cell["kind"]=="code" and not visible["code"] and not comments_only:
            continue
        event = inv["history"][seq-1]
        outcome = event["result"]
        lead = f"Turn {seq} · {event['state']}"
        if outcome:
            lead += " · " + outcome["kind"]
        match = {"no-result":"No completed answer", "exact-source":"Exact saved source",
                 "documented-revision":"Later revision recorded", "not-in-snapshot":"No current match",
                 "ambiguous":"Multiple matching cells", "non-cell":"No cell proposal"}[event["match"]]
        parts.append(disclosure(lead+" · "+match,
                                "<p>Instruction sent with the selected cell</p>"+pre(event["instruction"])))
    parts.append("</div>")
    return "".join(parts)


def _cell_info(cell, inv, piece, visible, sid, selected, whole):
    tags = ["Cell "+str(cell["number"]),cell["kind"].capitalize()]
    if cell["execution"] is not None:
        tags.append("Saved execution "+str(cell["execution"]))
    if cell["answers"]:
        tags.append(("Revised since turn " if cell["revision"] else "Source matches turn ")+
                    ", ".join(str(i) for i in cell["answers"]))
    if "role" in piece:
        tags.append(piece["role"].capitalize())
    if "status" in piece:
        tags.append(piece["status"].capitalize())
    if "origin" in piece:
        tags.append("Origin · "+piece["origin"])
    flag = '<div class="lineage" id="'+sid+'">' + escape("  /  ".join(tags))
    if visible["queries"] and "query" in piece and piece["query"] in selected:
        target = inv["cells"][piece["query"]]
        tag = "Related question" if any(inv["history"][i-1]["target"]==target["id"]
                                       for i in cell["answers"]) else "Editorial link"
        flag += '  /  <a href="#'+anchor(target["id"])+'">'+tag+' · cell '+str(target["number"])+'</a>'
    flag += "</div>"
    note = piece.get("note")
    if note:
        flag += '<p class="editor"><b>Reading note</b> '+escape(note)+'</p>'
    if "basis" in piece:
        flag += '<p class="basis">Evidence · '+escape(piece["basis"])+'</p>'
    return html(flag+_evidence(cell, inv, visible, whole))


def _outputs(cell, used_assets, indexes):
    parts = []
    for i, out in enumerate(cell["outputs"],1):
        content = [f'<div class="output"><b>Saved output {i}</b>']
        if out.get("view_state"):
            state = "A model entry is present." if out["view_state"]=="model-present" else "Only a view reference was saved."
            content.append("<p>"+state+" No original Python widget is running here.</p>")
        if out["status"] in ("unsupported","empty","error-withheld"):
            content.append("<p>Unavailable output · "+escape(out["status"])+".</p>")
        if out.get("asset"):
            used_assets.add(out["asset"])
            key, caption = indexes.figure(f"Saved output {i} from cell {cell['number']}")
            content.append('<figure id="'+key+'"><img src="assets/'+out["asset"]+'" alt="'+escape(caption)+'">'+
                           '<figcaption>'+escape(caption)+'</figcaption></figure>')
        if out.get("text"):
            content.append(pre(out["text"],"saved-text"))
        if out.get("withheld"):
            content.append("<p>MIME alternative withheld from this reading · "+
                           escape(", ".join(out["withheld"]))+"</p>")
        content.append("</div>")
        parts.append(html("".join(content)))
    return parts


def _close(credits, version, public):
    """The owner can add specific case credits without injecting Markdown or active content."""
    need(isinstance(credits,dict) and set(credits) <= {"direction","assistance","materials"} and
         isinstance(credits.get("materials",[]),list) and (not public or not credits),
         "credits", "Use plain private edition credits.")
    title = '<h2 id="about">Author and project information</h2>'
    by = escape(credits.get("direction","Source authors retain their work and judgments."))
    ai = escape(credits.get("assistance","This reader uses an AI-assisted template. "
                "The exporter makes no model calls. The authorship of selected material requires its own records."))
    table = [["wb scientific publishing", f"Gunwoo Park directed the publishing template {__version__}. "
              "Retain its MIT license and NOTICE.md when copying the template."],
             ["Quarto and Pandoc",f"Quarto {version[0]} and Pandoc {version[1]} generated the HTML and MathML. "
              "Retain the MIT notice for this Quarto edition, GPL-2.0-or-later for Pandoc and notices for bundled components if redistributing the tools."],
             ["Python",f"CPython {version[2]} read and checked the inputs. PSF license and bundled notices apply."]]
    table += credits.get("materials",[])
    need(all(isinstance(row,list) and len(row)==2 and all(isinstance(s,str) and s.strip() for s in row)
             for row in table),"credits","Use pairs of material and notice.")
    rows = "".join("<tr><th>"+escape(x)+"</th><td>"+escape(y)+"</td></tr>" for x,y in table)
    license_text = (TEMPLATES/"notebook-license.txt").read_text(encoding="utf-8")
    return html(title+'<p>'+by+' Gunwoo Park is the author and Project Director of '
                '<a href="https://github.com/gwpark-git/agentic-workbench">Agentic Workbench</a> (wb).</p>'
                '<h3 id="generation">AI generation details</h3><p>'+ai+'</p>'
                '<h3 id="notices">Software citations and license records</h3>'
                '<table class="notices"><thead><tr><th>Material</th><th>Citation or notice to retain</th></tr></thead>'
                '<tbody>'+rows+'</tbody></table>'+
                disclosure("MIT license for the reader scripts and styles",pre(license_text))+
                '<p><a href="#title-block-header">Back to the beginning ↑</a></p>')


def _preface(plan, view, inv, panel_ids, public, history, indexes):
    toc = []
    for section in plan["sections"]:
        toc.append('<a class="tier-'+str(section["level"])+'" href="#part-'+section["id"]+'">'+
                   escape(section["title"])+'</a>')
        for suffix, name in panel_ids.get(section["id"],[]):
            caption = 'Explore the data' if view=="interactive" else 'Saved readings'
            if sum(map(len,panel_ids.values()))>1:
                caption=escape(name)
            toc.append('<a class="board-link" href="#measurement-view'+suffix+'">↳ '+caption+'</a>')
    if history:
        toc.append('<a class="about" href="#order">Request sequence</a>')
    toc.append('<a class="about" href="#about">Sources and notices</a>')
    edition = "Public candidate · release unconfirmed" if public else "Private reading copy · "+inv["notebook"][:12]
    presentation = "Static fallback (no data controls supplied)" if view=="interactive" and not panel_ids else view.capitalize()
    scope = "Selected passages" if plan["coverage"]=="selection" else "Saved content in scope"
    message = "No notebook code ran to make this edition."
    if public:
        message += " Reviewed prose selection only."
    else:
        message += (" Cell numbers start at one. Turn numbers follow the selected request records. "
                    "A text match identifies saved content without proving insertion or acceptance. "
                    "On narrow screens, scroll sideways within a long equation or table.")
    return html('<a class="credit" href="#generation">AI-generated text</a>'
        '<nav id="contents" aria-label="Contents"><a href="#title-block-header" class="brand">wb / Notebook</a>'+
        indexes.render(toc)+'</nav>'
        '<div class="kicker">'+escape(TITLES[plan["purpose"]])+' &nbsp; / &nbsp; '+
        escape(plan["mode"].capitalize())+' &nbsp; / &nbsp; '+escape(presentation)+'</div>'
        '<p class="dek">'+escape(plan["introduction"])+'</p><p class="brief">'+edition+' · '+scope+
        '<br>'+message+'</p>')


def assemble(inv, plan, resolved, view, visible, versions, credits, board=None, public=False, labels=None, cues=None):
    """A single Pandoc write pass keeps mathematics and table structures editable."""
    all_sections = {s["id"]:s["title"] for s,_ in resolved}
    targets = defaultdict(list)
    selected, sections_with_panel = set(), defaultdict(list)
    viewers={b["cell"]:(b,"" if i==0 else "-"+str(i+1)) for i,b in enumerate(board or [])}
    for section, parts in resolved:
        for piece,cell,blocks in parts:
            selected.add(cell["id"])
            if cell["id"] in viewers:
                pack,suffix=viewers[cell["id"]]
                sections_with_panel[section["id"]].append((suffix,pack["title"]))
            if cell["query"]!="none" and not visible["queries"]:
                continue
            for b in blocks:
                for label in b.get("displays",[]):
                    k=label["id"]
                    targets[k].append(k)
                    targets[(cell["id"],k)].append(k)
                if b.get("fragment"):
                    targets[b["fragment"]].append(b["id"])
                    targets[(cell["id"], b["fragment"])].append(b["id"])
    need(set(viewers)<=selected, "panel_selection", "Select each panel's source cell.")
    history = [event for event in inv["history"] if event["target"] in selected
               and event["target_state"]=="current" and visible["queries"] and not public]
    indexes=Indexes(inv,resolved,visible,public,labels)
    slots=defaultdict(list)
    for cue in cues or []:
        slots[cue["target"]].append(cue)
    def notes(cid):
        return [html('<aside class="doc-note"><b>'+escape(v["status"])+'</b><p>'+escape(v["text"])+'</p></aside>')
                for v in slots.get(cid,[])]
    blocks = [None]
    if not public:
        blocks.extend(notes(None))
    used, warnings, pieces, heads, math, tables, codes = set(), [], Counter(), [], [], 0, []
    pictures={}
    vectors=[]
    for section, parts in resolved:
        root = section["level"]+1
        current_heading=section["title"]
        blocks.append(_heading(root,section["title"],"part-"+section["id"]))
        if section.get("lead"):
            blocks.append(html('<p class="lead">'+escape(section["lead"])+'</p>'))
        if section.get("see"):
            links = ['<a href="#part-'+k+'">'+escape(all_sections[k])+'</a>' for k in section["see"]]
            blocks.append(html('<p class="related">Related reading &nbsp; '+" · ".join(links)+'</p>'))
        local=[]
        for _,cell,segment in parts:
            if cell["query"]!="none" and not visible["queries"]:
                continue
            levels=[b["level"] for b in segment if b["type"]=="Header"]
            if levels:
                local.extend('<li><a href="#'+b["id"]+'">'+escape(b["title"])+'</a></li>'
                             for b in segment if b["type"]=="Header" and b["level"]==min(levels))
        if len(local)>1:
            labels=[s.split('">',1)[1].split('</a>')[0] for s in local]
            counts,seen=Counter(labels),Counter()
            for i,label in enumerate(labels):
                seen[label]+=1
                if counts[label]>1:
                    local[i]=local[i].replace("</a>",f" · {seen[label]} of {counts[label]}</a>")
            blocks.append(html('<details class="local-toc"><summary>Inside this section</summary><ol>'+
                               "".join(local)+'</ol></details>'))
        stack = []
        for piece, cell, segment in parts:
            cid = cell["id"]
            pieces[cid] += 1
            tag = anchor(cid) if pieces[cid]==1 else anchor(cid)+"-"+segment[0]["id"]
            include = cell["query"]=="none" or visible["queries"]
            if include and (cell["kind"]=="markdown" or visible["code"] or cell["query"]!="none"):
                need(not any(PROTECTED.search(canonical(b["ast"])) for b in segment),
                     "source_shortcode", "Quarto shortcodes are disabled in selected source blocks.")
            if not public:
                blocks.append(_cell_info(cell,inv,piece,visible,tag,selected,len(segment)==len(cell["blocks"])))
            method_block=None
            if cell["kind"]=="markdown" and include:
                # The heading stack is reconstructed for this complete selection only.
                if plan["mode"]!="original":
                    stack = []
                for item in segment:
                    node = _sanitize(item["ast"],cell,targets,used,warnings,visible["code"],pictures)
                    if node["t"]=="Header":
                        current_heading=item["title"] or section["title"]
                        original = item["level"]
                        while stack and stack[-1]>=original:
                            stack.pop()
                        stack.append(original)
                        depth = min(6,root+len(stack))
                        node["c"][0:2] = [depth,[item["id"],[],[]]]
                        heads.append((item["id"],depth))
                    if node["t"]=="Table":
                        tables += 1
                        caption="Table "+str(tables)+" · "+indexes.name(item["id"],plain(current_heading) or "Saved table")
                        blocks.append(html(indexes.label(item["id"],caption)))
                    tags,formulas=[],[]
                    for child in pandoc.walk(node):
                        if child.get("t")=="Image":
                            target=child["c"][-1][0]
                            if target.endswith(".svg"):
                                vectors.append(pictures[target.removeprefix("assets/")])
                            alt=pandoc.plain(child["c"][1]) or current_heading
                            key,caption=indexes.figure(alt)
                            blocks.append(html('<div class="object-label" id="'+key+'">'+escape(caption)+'</div>'))
                        if child.get("t")=="Math":
                            formula = child["c"][1].strip()
                            math.append(formula)
                            formulas.append((formula,child["c"][0]["t"]=="DisplayMath"))
                            tags.extend(re.findall(r"\\tag\{([a-zA-Z0-9._-]+)\}",formula))
                    marks=indexes.math_links(item,section,current_heading,formulas)
                    if marks:
                        blocks.append(html(marks))
                    blocks.append(node)
                    if tags and node["t"] not in ("Header","Table"):
                        blocks.append(html('<div class="eq-label" id="'+item["id"]+'">'+
                                           " · ".join("("+v+")" for v in tags)+'</div>'))
            elif cell["kind"]!="markdown":
                shown_query = cell["query"]!="none" and visible["queries"]
                if include and visible["code"] and not shown_query:
                    codes.append(cell["source"])
                    method_block=html(disclosure("Saved "+("code" if cell["kind"]=="code" else "raw cell")+
                                                     " · inert", pre(cell["source"],"cell-source")))
                    if cid not in viewers:
                        blocks.append(method_block)
            if visible["outputs"]:
                blocks.extend(_outputs(cell,used,indexes))
            if cid in viewers:
                from .panels import panel_html
                pack,suffix=viewers[cid]
                blocks.append(html(panel_html(pack,view,suffix,indexes)))
                if method_block:
                    blocks.append(method_block)
            if not public and pieces[cid]==1:
                blocks.extend(notes(cid))
        blocks.append(html('<a class="back" href="#contents">Contents ↑</a>'))
    if history:
        timeline=[]
        for event in history:
            target=event["target"]
            response=event["saved"]
            name={"no-result":"No completed answer","ambiguous":"Ambiguous content match",
                  "non-cell":"No cell proposal","not-in-snapshot":"No match in this edition",
                  "documented-revision":"Later revision","exact-source":"Exact source match"}[event["match"]]
            if response in selected:
                name='<a href="#'+anchor(response)+'">'+name+' · cell '+str(inv["cells"][response]["number"])+'</a>'
            timeline.append('<li><a href="#'+anchor(target)+'">Turn '+str(event["sequence"])+
                            ' · cell '+str(inv["cells"][target]["number"])+'</a> · '+event["state"]+' · '+name+'</li>')
        blocks.append(html('<h2 id="order">Request sequence</h2><p>Selected operations in recorded order. '
                           'Follow links to questions and matching replies included in this reading.</p>'
                           '<ul class="timeline">'+"".join(timeline)+'</ul>'))
    blocks[0]=_preface(plan,view,inv,sections_with_panel,public,history,indexes)
    blocks.append(_close(credits,versions,public))
    document = {"pandoc-api-version":inv["api"],"meta":{},"blocks":blocks}
    body = convert(versions[3],canonical(document),"json",WRITER,"--wrap=none","--markdown-headings=atx")
    # Check the whole generated fragments, including long series, before Quarto sees them.
    offset=0
    figures=GraphicElements()
    for block in blocks:
        if block["t"]!="RawBlock":
            continue
        fragment=block["c"][1].strip()
        index=body.find(fragment,offset)
        need(index>=0,"fragment_changed","Generated text or graphic changed in the Quarto source.")
        offset=index+len(fragment)
        figures.feed(fragment)
    figures.close()
    # Title is a JSON-quoted YAML scalar. All operator prose is plain text.
    need(not re.search(r"[\\<>!{}\[\]`\r\n]",plan["title"]), "plain_title", "Use a plain document title.")
    need(not PROTECTED.search(body+plan["title"]), "source_shortcode",
         "Quarto shortcodes are disabled in Notebook editions. Review the selected passage.")
    need(not re.search(r"(?m)^\s*[-.]{3}\s*\n(?:[a-zA-Z_-]+:\s*.*\n)+[-.]{3}\s*$",body),
         "metadata_block","Embedded front matter is withheld.")
    files = {"reader.css":(TEMPLATES/"notebook.css").read_bytes()}
    for name in sorted(used):
        files["assets/"+name]=pictures[name] if name in pictures else inv["_assets"][name]
    header = """---
title: %s
lang: en
format:
  html:
    minimal: true
    embed-resources: true
    theme: none
    css: reader.css
    html-math-method: mathml
    toc: false
    section-divs: false
    anchor-sections: false
    highlight-style: none
    code-copy: false
    smooth-scroll: false
    link-external-newwindow: false
execute:
  enabled: false
from: markdown+tex_math_dollars-smart-citations-latex_macros
---

""" % json.dumps(plan["title"],ensure_ascii=False)
    if board and view=="interactive":
        from .panels import panel_assets
        files["controls.html"]=panel_assets(board)
        header=header.replace("    css: reader.css","    css: reader.css\n    include-after-body: controls.html")
    return header+body,files,dict(heads=heads,math=math,tables=tables,codes=codes,vectors=vectors,
                                  warnings=sorted(set(warnings)),graphics=figures.graphics,
                                  figures=indexes.figures, equations=indexes.equations,displays=indexes.displays,requests=len(indexes.requests))


class GraphicElements(HTMLParser):
    """Compare generated preview geometry before and after the HTML writer."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.graphics = []

    def handle_starttag(self, tag, attrs):
        if tag in ("svg","polyline","circle","rect","path","text"):
            self.graphics.append((tag,tuple(sorted(attrs))))


class Proof(GraphicElements):
    """Read the real product. A successful process exit does not prove a readable edition."""

    def __init__(self):
        super().__init__()
        self.ids, self.links, self.heads, self.math = [],[],[],[]
        self.literal_math = []
        self.display_positions = []
        self.capture = None
        self.scripts, self.code, self.images = [],[],[]
        self.tables = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        need(tag not in ("iframe","object","embed","form","base","link","video","audio","source")
             and not any(k.startswith("on") or k in ("srcset","srcdoc","action") for k in a)
             and not (tag=="meta" and "http-equiv" in a), "active_content", "Unexpected active element.")
        super().handle_starttag(tag,attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if ((tag=="math" and a.get("display")=="block") or
                (tag=="span" and a.get("class")=="wb-tex-display")):
            self.display_positions.append((len(self.math)+1,a.get("id")))
        if tag=="code" and a.get("class")=="wb-tex":
            self.literal_math.append(len(self.math)+1)
            self.capture="code"
            self.math.append("")
        if tag in ("h1","h2","h3","h4","h5","h6"):
            self.heads.append((a.get("id"),int(tag[1])))
        if tag=="table" and "notices" not in (a.get("class") or "").split():
            self.tables += 1
        if tag=="annotation" and a.get("encoding")=="application/x-tex":
            self.capture = "annotation"
            self.math.append("")
        if tag=="pre" and "cell-source" in (a.get("class") or "").split():
            self.capture = "pre"
            self.code.append("")
        if tag=="script":
            need("src" not in a, "active_content", "Unexpected remote script.")
            self.capture = "script"
            self.scripts.append((a,""))
        if "src" in a:
            need(tag=="img" and a["src"].startswith(("data:image/png;base64,","data:image/jpeg;base64,","data:image/svg+xml;base64,")),
                 "external_asset", "Expected an embedded image.")
            self.images.append(a["src"])
        if "href" in a:
            if a["href"].startswith("#"):
                self.links.append(a["href"][1:])
            else:
                need(_link(a["href"]), "external_asset", "Expected a safe reference.")

    def handle_endtag(self,tag):
        if self.capture==tag:
            self.capture=None

    def handle_data(self,data):
        if self.capture in ("annotation","code"):
            self.math[-1]+=data
        elif self.capture=="pre":
            self.code[-1]+=data
        elif self.capture=="script":
            a,s = self.scripts[-1]
            self.scripts[-1]=(a,s+data)


def verify(rendered, expected, board, view):
    proof = Proof()
    proof.feed(rendered)
    proof.close()
    need([src for src in proof.images if src.startswith("data:image/svg+xml;")]==
         ["data:image/svg+xml;base64,"+base64.b64encode(raw).decode() for raw in expected.get("vectors",[])],
         "graphic_changed","The rendered diagrams differ from the selected static images.")
    need(len(proof.ids)==len(set(proof.ids)) and not (set(proof.links)-set(proof.ids)),
         "broken_links", "Ambiguous or missing reader anchor.")
    need({d["id"] for d in expected.get("displays",[])}<=set(proof.ids),"display_lost","A display label was lost.")
    need([s.strip() for s in proof.math]==expected["math"], "formula_changed",
         "The exported TeX changed or a formula is missing. Check the selected cells.")
    if "displays" in expected:
        need(proof.display_positions==[(r["math"],r["id"]) for r in expected["displays"]],
             "display_changed","The order or type of a display equation changed.")
    need(proof.code==[x.replace("\r\n","\n").replace("\r","\n") for x in expected["codes"]],
         "source_changed", "Source changed in HTML.")
    need([v for v in proof.heads if (v[0] or "").startswith("b-")]==expected["heads"],
         "heading_changed", "Heading identity or depth changed.")
    need(proof.tables==expected["tables"], "table_changed", "Table count changed after rendering.")
    need(proof.graphics==expected.get("graphics",[]), "graphic_changed",
         "One or more saved graphic elements changed or disappeared during rendering.")
    if board and view=="interactive":
        from .panels import render_script, encoded_data
        need(len(proof.scripts)==len(board)+1 and all(
             attrs.get("type")=="application/json" and data.strip()==encoded_data(pack)
             for (attrs,data),pack in zip(proof.scripts[:-1],board,strict=True))
             and proof.scripts[-1][1].strip()==render_script().strip(), "active_content",
             "Only this publisher's data-only controls are allowed.")
    else:
        need(not proof.scripts, "active_content","Static reading must work without scripts.")
    warnings=list(expected["warnings"])
    if proof.literal_math:
        warnings.append("Some formulas are preserved as TeX source. Search for 'TeX source (not typeset)'.")
    return dict(math=len(proof.math), literal_tex=proof.literal_math,
                displays=len(expected.get("displays",[])), tables=proof.tables, source_headings=len(expected["heads"]),
                anchors=len(proof.ids), links=len(proof.links), images=len(proof.images),
                code_sources=len(proof.code), graphic_elements=len(proof.graphics), scripts=len(proof.scripts), warnings=warnings,
                figures=expected.get("figures",0),key_equations=len(expected.get("equations",[])))

