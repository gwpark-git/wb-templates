"""Deterministic draft and the narrow AI and human section interface."""
from __future__ import annotations

from collections import defaultdict
import re
from .extract import need
from .conventions import preferences
from .plan import automatic, blank, resolve, text, PURPOSES
from ..policy import digest


def short(label, n=90):
    label = " ".join(label.split())
    return label if len(label)<=n else label[:n-1].rstrip()+"…"


def heading(cell):
    return next((b["title"] for b in cell["blocks"] if b["type"]=="Header" and b["title"]),"")


def suggestion(cell):
    s = cell["hint"] or heading(cell)
    if not s and cell["query"]!="none":
        s = cell["source"].lstrip("# \n").split("\n")[0]
    return short(s) if s else "Cell "+str(cell["number"])


def draft(inv, title="Notebook reading", purpose="learning"):
    """Build readable units without asserting adjacency establishes authorship."""
    plan=automatic(inv)
    cells=[c for c in inv["cells"].values() if not blank(c)]
    need(cells,"empty_note","No saved reading content. Add a Code or Markdown cell.")
    starts={}
    defaults,_=preferences(inv.get("cues",[]))
    title=short(defaults.get("title",title),170)
    for cue in inv.get("cues",[]):
        if cue["action"] in ("section","page") and cue["target"]:
            starts[cue["target"]]=short(cue["text"],170)
    plan.update(mode="custom",purpose=purpose,title=title,sections=[],
                introduction="Read the saved observations with their assumptions and limits. Section titles organize the discussion. Request labels show the available evidence.")
    for cell in cells:
        cid=cell["id"]
        major=next((x for x in cell["blocks"] if x["type"]=="Header" and x["level"]<=2),None)
        if not plan["sections"] or cid in starts or (not starts and (cell["query"]!="none" or
                (major and (major==cell["blocks"][0]) and not cell["answers"]))):
            label=starts.get(cid) or suggestion(cell)
            if label=="Cell "+str(cell["number"]):
                label="Opening notes"
            plan["sections"].append(dict(id="s-"+digest(cid)[:14],title=label,level=1,pieces=[]))
        plan["sections"][-1]["pieces"].append(dict(cell=cid))
    return plan


def compact(inv,plan):
    """Exchange whole-cell decisions only. A complete block plan stays separate."""
    groups=[]
    for section in plan["sections"]:
        groups.append(dict(title=section["title"],level=section["level"],
                           cells=[inv["cells"][p["cell"]]["number"] for p in section["pieces"]]))
    return dict(schema="wb.reading.tree.v1",notebook=inv["notebook"],title=plan["title"],
                purpose=plan["purpose"],sections=groups)


def expand(inv,tree):
    """Editors cannot manufacture scientific review, chronology, file paths or markup."""
    need(isinstance(tree,dict) and set(tree)=={"schema","notebook","title","purpose","sections"}
         and tree["schema"]=="wb.reading.tree.v1" and tree["notebook"]==inv["notebook"]
         and tree["purpose"] in PURPOSES and isinstance(tree["sections"],list)
         and 1<=len(tree["sections"])<=len(inv["cells"]) and text(tree["title"],180)
         and not re.search(r"[\\<>!{}\[\]`\r\n]",tree["title"]),
         "tree","Check this saved edition, document title and section tree.")
    current={c["number"]:c for c in inv["cells"].values() if not blank(c)}
    plan=draft(inv)
    plan.update(title=tree["title"], purpose=tree["purpose"],mode="custom",sections=[])
    for row in tree["sections"]:
        need(isinstance(row,dict) and set(row)=={"title","level","cells"} and isinstance(row["cells"],list)
             and row["cells"] and all(type(n) is int and n in current for n in row["cells"]),
             "tree_cell","Use existing nonempty cell numbers, each exactly once.")
        pieces=[{"cell":current[n]["id"]} for n in row["cells"]]
        plan["sections"].append(dict(id="s-"+digest(pieces[0]["cell"])[:14],level=row["level"],
                                     title=row["title"],pieces=pieces))
    resolve(inv,plan)
    return plan


def review(inv,plan,show_queries=True):
    """Headings and short hints only. These still require an explicit sharing decision."""
    result=[]
    seen=defaultdict(list)
    for section,parts in resolve(inv,plan):
        group=[]
        for piece,c,blocks in parts:
            visible=show_queries or c["query"]=="none"
            heads=[short(b["title"]) for b in blocks if visible and b["type"]=="Header"]
            for name in set(heads):
                seen[name].append(c["number"])
            group.append(dict(cell=c["number"],kind=c["kind"],question=c["query"],hint=short(c["hint"]) if visible else "",
                              headings=heads[:7],more_headings=max(0,len(heads)-7),
                              equations=sum(b["math"] for b in blocks),
                              tables=sum(b["type"]=="Table" for b in blocks),
                              outputs=[o["status"] for o in c["outputs"]][:8],
                              cues=[short(x["action"]+" · "+x["text"],240) for x in inv.get("cues",[])
                                    if x["target"]==c["id"]]))
        result.append(dict(section=section["title"],cells=group))
    return dict(groups=result,repeated_headings=[dict(title=k,cells=v) for k,v in seen.items() if len(v)>1][:24],
                placements=[dict(marker=c["marker"],action=c["action"],from_cell=inv["cells"][c["cell"]]["number"],
                                 to_cell=inv["cells"][c["target"]]["number"] if c["target"] else None,
                                 placement=c["placement"],text=short(c["text"],160)) for c in inv.get("cues",[])],
                pending=[short(c["text"],100) for c in inv.get("cues",[]) if c["placement"] in ("missing","suggested","late")],
                rule_cells_withheld=sum(c.get("rule_withheld",False) for c in inv["cells"].values()))


def choose_views(inv,boards):
    """Plot: panel number / case number, or exact panel name | saved condition."""
    results=[]
    by_cell={b["cell"]:b for b in boards}
    for cue in inv.get("cues",[]):
        if cue["action"] not in ("plot","note"):
            continue
        result=dict(cue,status="Editorial note · review the requested conditions")
        results.append(result)
        board=by_cell.get(cue["target"])
        if not board or cue["action"]!="plot" or cue.get("placement")=="suggested":
            continue
        name,bar,label=cue["text"].partition("|")
        match=re.fullmatch(r"\s*([1-9]\d{0,2})\s*/\s*([1-9]\d{0,2})\s*",cue["text"])
        options=[]
        for i,panel in enumerate(board["panels"]):
            for j,row in enumerate(panel["cases"]):
                if ((match and (i+1,j+1)==(int(match[1]),int(match[2]))) or
                    (bar and panel["name"].casefold()==name.strip().casefold() and
                     row["label"].casefold()==label.strip().casefold())):
                    options.append((panel,j))
        if len(options)==1:
            panel,j=options[0]
            panel.setdefault("_print",[])
            if j not in panel["_print"]:
                need(len(panel["_print"])<8,"plot_limit","Select up to eight conditions per tool.")
                panel["_print"].append(j)
            panel["initial"]=panel["_print"][0]
            result["status"]="Selected saved view · "+panel["name"]+" · "+panel["cases"][j]["label"]
    return results
