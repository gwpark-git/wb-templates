"""Stable labels for display mathematics. Never rewrite a source Notebook."""
from __future__ import annotations

from collections import Counter
from html import escape, unescape
import re
from .. import pandoc
from ..policy import digest, PublicationError

LABEL = r"[A-Za-z][A-Za-z0-9._:-]{0,79}"
NATIVE = re.compile(r"(?<!\\)\\label\s*\{([^{}]*)\}")
COMMENT = re.compile(r"<!--\s*(?:\[EQ\]\s*:?\s*("+LABEL+r")(?:\s*\|\s*([^<>|\r\n]{1,140}?))?|\\label\{("+LABEL+r")\})\s*-->",re.I)
START = re.compile(r"<!--\s*(?:\[EQ\]|\\label\{)",re.I)


def check(test,message):
    if not test:
        raise PublicationError("equation_label",message)


def display(node):
    return node.get("t")=="Math" and node["c"][0]["t"]=="DisplayMath"


def bind(nodes,cid):
    """Match only a literal Pandoc HTML comment immediately after a display.

    Inline code, fenced blocks, raw containers and unrelated prose cannot
    introduce a label. The AST of a formula is never edited.
    """
    seen=Counter()
    previous=None
    clean=[]
    positions={}
    def attach(node):
        nonlocal previous
        if display(node):
            formula=node["c"][1].strip()
            names=NATIVE.findall(formula)
            check(len(names)<=1 and all(re.fullmatch(LABEL,n) for n in names),
                  "Use one short, unique TeX label for each display.")
            seen[formula]+=1
            auto="eq-"+digest(cid+"\n"+formula+"\n"+str(seen[formula]))[:16]
            previous=dict(id=names[0] if names else auto,origin="tex" if names else "generated",name="")
            positions[id(node)]=previous
        elif node.get("t") in ("RawBlock","RawInline") and node["c"][0]=="html":
            raw=node["c"][1].strip()
            if START.match(raw):
                mark=COMMENT.fullmatch(raw)
                check(mark and previous is not None,"Put a valid [EQ] comment immediately under one display equation.")
                label=mark[1] or mark[3]
                check(previous["origin"]=="generated" or previous["id"]==label,
                      "Conflicting TeX and Markdown labels. Keep one name for the display.")
                if previous["origin"]=="generated":
                    previous.update(id=label,origin="comment")
                previous["name"]=(mark[2] or "").strip()
                previous=None
                return False
            previous=None
        elif node.get("t") not in ("Space","SoftBreak","LineBreak"):
            previous=None
        return True
    for node in nodes:
        if node["t"] in ("Plain","Para"):
            previous=None
            body=[]
            for item in node["c"]:
                if attach(item):
                    body.append(item)
                elif body and body[-1].get("t") in ("SoftBreak","LineBreak"):
                    body.pop()
            node["c"]=body
            if body:
                clean.append(node)
        else:
            if node["t"]!="RawBlock":
                previous=None
            if not attach(node):
                continue
            clean.append(node)
        # Nested table and list mathematics also get stable fallback labels.
        last=previous
        for child in pandoc.walk(node):
            if display(child) and id(child) not in positions:
                attach(child)
        previous=last
    return [(node,[positions[id(x)] for x in pandoc.walk(node) if display(x)]) for node in clean]


def validate(cells):
    names=set()
    for c in cells.values():
        for b in c["blocks"]:
            for row in b.get("displays",[]):
                check(row["id"] not in names,"Duplicate display label "+row["id"]+". Choose a unique label and retry.")
                names.add(row["id"])


def locate(html,rows):
    """Keep Pandoc's literal TeX when conversion fails. Verify it in reader.verify."""
    def literal(match):
        kind, text = match.groups()
        delimiter = "$$" if kind == "display" else "$"
        check(text.startswith(delimiter) and text.endswith(delimiter)
              and len(text)>2*len(delimiter), "Incomplete TeX in Quarto output.")
        source = unescape(text[len(delimiter):-len(delimiter)])
        style = "display:block;" if kind=="display" else ""
        return ('<span class="wb-tex-'+kind+'" style="'+style+'overflow-wrap:anywhere">'
                '<strong>TeX source (not typeset)</strong> '
                '<code class="wb-tex" style="white-space:pre-wrap;overflow-wrap:anywhere">'
                +escape(source)+'</code></span>')
    html=re.sub(r'<span class="math (display|inline)">([^<]*)</span>',literal,html)
    by_id={row["id"] for row in rows}
    pattern=r'<span class="display-anchor" id="('+LABEL+r')"></span>'
    check(re.findall(pattern,html)==[v["id"] for v in rows] and len(rows)==len(by_id),
          "Display labels changed in Quarto output.")
    html=re.sub(pattern,"",html)
    tags=r'<math\b(?=[^>]*\bdisplay="block")|<span(?= class="wb-tex-display")'
    check(len(re.findall(tags,html))==len(rows),
          "A display equation was lost or added. Check the equation delimiters in the selected cells.")
    order=iter(rows)
    return re.sub(tags,lambda m:m[0]+' id="'+next(order)["id"]+'"',html)
