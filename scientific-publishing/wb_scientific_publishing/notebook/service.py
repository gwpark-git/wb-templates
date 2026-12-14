"""Trusted server adapter for one caller-authorized, in-memory Notebook snapshot.

The HTTP owner supplies bytes, identity and operator-selected paths. A client
may send reading choices but cannot supply an executable, template or path.
"""
from __future__ import annotations

import base64
import io
import re
from pathlib import Path
import tempfile
from types import SimpleNamespace
import zipfile

from . import cli, editorial
from .conventions import alias, preferences
from .extract import extract, need, decode
from .plan import automatic, blank, anchor
from .panels import validate_panel
from ..policy import Scope, canonical, digest, save_json


def _preset(inv, source, choices):
    """Reuse only an operator-selected mapping with the same cell IDs and text."""
    template=source.get("template")
    notices=[]
    labels={}
    stamp=[(c["id"],c["sha256"]) for c in inv["cells"].values() if not blank(c)]
    if not template or choices=="original" or any(c["action"] in ("title","page","section") for c in inv["cues"]):
        return None,labels,notices
    if digest(canonical(stamp))!=template.get("stamp"):
        return None,labels,["Reading order changed. The previous editorial tree was set aside."]
    numbers={c["id"]:c["number"] for c in inv["cells"].values()}
    model=template["tree"]
    groups=[dict(section,cells=[numbers[i] for i in section["cells"]]) for section in model["sections"]]
    result=editorial.expand(inv,dict(model,notebook=inv["notebook"],sections=groups))
    for cid,label in template.get("requests",{}).items():
        if cid in numbers:
            cell=inv["cells"][cid]
            if cell["query"]=="none":
                cell["query"]="candidate"
            labels[anchor(cid)]=label
    labels.update(template.get("equations",{}))
    notices.append("Reused the reviewed arrangement for these exact cell texts. Sending and acceptance remain unverified.")
    return result,labels,notices


def _panels(inv,preset,notices):
    selected,options=[],[]
    for entry in preset.get("panels",[]):
        path=Path(entry["path"])
        data=Scope([path.parent]).read(path)
        need(digest(data)==entry["sha256"],"panel_changed","The operator's reviewed plot data changed.")
        panel=decode(data)
        c=inv["cells"].get(panel["cell"])
        if not c or c["sha256"]!=panel["source_sha256"] or c["rule_withheld"]:
            notices.append("The display cell changed. Its reviewed plots were set aside.")
            continue
        selected.append(validate_panel(panel,inv))
        options.append(dict(cell=c["number"],tools=[dict(name=p["name"],cases=[v["label"] for v in p["cases"]])
                                                    for p in panel["panels"]]))
    return selected,options


def _zip(edition):
    data=io.BytesIO()
    with zipfile.ZipFile(data,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for path in sorted(edition.glob("chapter-*.html")):
            z.writestr(path.name,path.read_bytes())
    return data.getvalue()


def document(raw, action, settings, *, name, preset=None, researcher="", tree=None, view="static",
             mode="outline", show_code=True, show_queries=True):
    """Never adopt rules, edit a drive, run cells or contact a model."""
    need(action in ("outline","html","pages","pdf") and mode in ("outline","original","query")
         and view in ("static","interactive") and type(show_code) is bool and type(show_queries) is bool
         and (researcher=="" or alias(researcher)) and len(raw)<=32*1024**2,
         "settings","Use a supported reading mode and researcher abbreviation.")
    preset=preset or {}
    with tempfile.TemporaryDirectory(prefix="wb-reading-") as directory:
        root=Path(directory)
        inputs=root/"saved"
        inputs.mkdir()
        (inputs/"book.ipynb").write_bytes(raw)
        scope=Scope([inputs])
        inv=extract(scope,inputs/"book.ipynb",settings["quarto"],researcher=researcher)
        need(any(not blank(c) for c in inv["cells"].values()),"empty_note","The saved Notebook has no reading content.")
        proposal,labels,notices=_preset(inv,preset,mode)
        formatting,warnings=preferences(inv["cues"])
        notices.extend(warnings)
        panels,options=_panels(inv,preset,notices)
        safe=re.sub(r"[^\w .()–-]"," ",name).strip()[:130] or "Notebook reading"
        if mode=="outline":
            plan=proposal or editorial.draft(inv,safe)
        else:
            plan=automatic(inv,mode)
            plan["title"]=editorial.short(formatting.get("title",safe),170)
        if tree is not None:
            plan=editorial.expand(inv,tree)
        if inv.get("widgets",{}).get("models") or any(o.get("view_state") for c in inv["cells"].values() for o in c["outputs"]):
            notices.append("A saved widget cannot run Python in this copy. Only saved outputs and explicitly listed reconstructions are available.")
        meta=dict(notebook=inv["notebook"],executed_cells=False,notices=notices)
        if action=="outline":
            cues=editorial.choose_views(inv,panels)
            return dict(meta,tree=editorial.compact(inv,plan),review=editorial.review(inv,plan,show_queries),formatting=formatting,
                        panels=options,cues=cues,mode=mode)
        if not show_queries:
            hidden=set()
            for c in inv["cells"].values():
                if c["query"]!="none":
                    hidden.add(anchor(c["id"]))
                    for b in c["blocks"]:
                        hidden.update("eq-"+b["id"]+"-"+str(i+1) for i in range(b["math"]))
            labels={k:v for k,v in labels.items() if k not in hidden}
        if labels:
            save_json(inputs/"labels.json",labels)
        for i,panel in enumerate(panels):
            save_json(inputs/f"panel-{i}.json",panel)
        save_json(inputs/"plan.json",plan)
        credits=preset.get("credits",{}) if proposal else {}
        if credits:
            save_json(inputs/"credits.json",credits)
        edition=root/"edition"
        edition.mkdir()
        args=SimpleNamespace(quarto=settings["quarto"],chromium=settings.get("chromium"),
               plan=inputs/"plan.json",tree=None,labels=inputs/"labels.json" if labels else None,
               panels=[inputs/f"panel-{i}.json" for i in range(len(panels))],hide_outputs=False,
               credits=inputs/"credits.json" if credits else None,hide_code=not show_code,
               hide_queries=not show_queries,audience="private",release=None,mode=None,
               view="static" if action=="pdf" else view,multipage=action=="pages",pdf=action=="pdf")
        receipt=cli._build(args,scope,inv,edition)
        ext={"html":"html","pages":"zip","pdf":"pdf"}[action]
        raw=_zip(edition) if action=="pages" else (edition/("note."+ext)).read_bytes()
        need(len(raw)<=64*1024**2,"size","Use a smaller document for a browser download.")
        return dict(meta,extension=ext,sha256=digest(raw),bytes=len(raw),content=base64.b64encode(raw).decode("ascii"),
                    checks=receipt["verification"],controls=receipt["controls"])
