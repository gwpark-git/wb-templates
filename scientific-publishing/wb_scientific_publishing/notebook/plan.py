"""A common, pinned reading order for saved Notebook editions."""
from __future__ import annotations

import re
from collections import defaultdict
from .extract import need
from ..policy import digest

PURPOSES = ("chronicle","theory","computation","learning","demonstration")
MODES = ("original","query","semantic","custom")
SID = re.compile(r"[a-z][a-z0-9-]{0,62}\Z")
ROLES = ("saved","question","answer","assumption","result","method","outline","comment")
DISPOSITIONS = ("saved","unchecked","checked","superseded","open")


def anchor(cell_id):
    return "cell-" + digest(cell_id)[:16]


def text(value, limit=500):
    return isinstance(value,str) and 0 < len(value) <= limit and value.strip() and "\0" not in value


def blank(cell):
    return not (cell["blocks"] or cell["outputs"])


def automatic(inv, mode="original"):
    """Build conservatively. Adjacency alone never joins a reply to a question."""
    need(mode in ("original","query"), "plan_required", "Supply a reviewed plan for this mode.")
    groups = {}
    saved = [c for c in inv["cells"].values() if not blank(c)]
    if mode == "original":
        groups["original"] = dict(id="original", title="Notebook in saved order", level=1,
                                  pieces=[{"cell":c["id"]} for c in saved])
    else:
        for cell in saved:
            cid = cell["id"]
            if cell["query"] != "none":
                label = {"recorded":"Request", "marked":"Marked question", "candidate":"Possible request"}[cell["query"]]
                groups[cid] = dict(id="q-"+digest(cid)[:14], title=f"{label} at cell {cell['number']}",
                                   level=1, pieces=[{"cell":cid}])
        other = []
        for cell in saved:
            cid = cell["id"]
            if cid in groups:
                continue
            targets = {inv["history"][seq-1]["target"] for seq in cell["answers"]
                       if inv["history"][seq-1]["target_state"] == "current"}
            if len(targets)==1 and next(iter(targets)) in groups:
                target = next(iter(targets))
                groups[target]["pieces"].append(dict(cell=cid, query=target))
            else:
                other.append(dict(cell=cid))
        if other:
            groups[None] = dict(id="unmapped", title="Other saved material", level=1, pieces=other)
    return dict(schema="wb.notebook.plan.v1", notebook=inv["notebook"], records=inv["records"],
                title="Saved notebook", purpose="chronicle", mode=mode, coverage="all",
                introduction="Read the stored cells and the available evidence for each request.",
                sections=list(groups.values()))


def _slice(cell, piece):
    ids = [b["id"] for b in cell["blocks"]]
    need(ids, "empty_part", "Choose a cell with saved content.")
    lo, hi = piece.get("from",ids[0]), piece.get("through",ids[-1])
    need(lo in ids and hi in ids and ids.index(lo) <= ids.index(hi),
         "block_selection", "A block selector is stale or reversed.")
    return cell["blocks"][ids.index(lo):ids.index(hi)+1]


def resolve(inv, plan):
    """Check all references before rendering. Splits are inclusive, intact AST ranges."""
    fields = {"schema","notebook","records","title","purpose","mode","coverage","introduction","sections"}
    need(isinstance(plan,dict) and set(plan)==fields and plan["schema"]=="wb.notebook.plan.v1",
         "plan", "Use a complete notebook plan.")
    need((plan["notebook"],plan["records"]) == (inv["notebook"],inv["records"]),
         "stale_plan", "Notebook or evidence changed. Review the delta and issue a new plan.")
    need(plan["purpose"] in PURPOSES and plan["mode"] in MODES and plan["coverage"] in ("all","selection")
         and text(plan["title"],180) and text(plan["introduction"],2400)
         and isinstance(plan["sections"],list) and plan["sections"], "plan", "Missing reading purpose or sections.")
    cells = inv["cells"]
    ids, used, result, order = set(), set(), [], []
    editorial = set()
    previous_level = 0
    for section in plan["sections"]:
        need(isinstance(section,dict) and set(section) <= {"id","title","level","pieces","lead","see"}
             and isinstance(section.get("id"),str) and SID.fullmatch(section["id"]) and section["id"] not in ids
             and text(section.get("title"),180) and type(section.get("level")) is int
             and 1 <= section["level"] <= min(4,previous_level+1)
             and isinstance(section.get("pieces"),list) and section["pieces"]
             and ("lead" not in section or text(section["lead"],2400))
             and isinstance(section.get("see",[]),list), "section", "Invalid section, nesting or duplicate ID.")
        previous_level = section["level"]
        ids.add(section["id"])
        parts = []
        for piece in section["pieces"]:
            need(isinstance(piece,dict) and set(piece) <= {
                "cell","from","through","query","role","note","status","basis","origin"}
                and piece.get("cell") in cells and piece.get("role","saved") in ROLES
                and piece.get("status","saved") in DISPOSITIONS
                and ("note" not in piece or text(piece["note"],2000))
                and ("basis" not in piece or text(piece["basis"],500))
                and piece.get("origin","undetermined") in ("researcher","generated","supplied","editorial","undetermined")
                and (piece.get("status") not in ("checked","superseded") or "basis" in piece)
                and (piece.get("origin") not in ("researcher","generated") or "basis" in piece),
                "piece", "Invalid piece or missing evidence for attribution or status.")
            cell = cells[piece["cell"]]
            if piece.get("role")=="question" and cell["query"]=="none":
                need(plan["mode"] in ("semantic","custom") and "basis" in piece,
                     "question_basis", "An editorial question needs a reason in a semantic or custom plan.")
                editorial.add(cell["id"])
                cell = dict(cell, query="editorial")
            blocks = _slice(cell,piece)
            for block in blocks:
                need(block["id"] not in used, "overlap", "Select each block once. Use see for a cross-reference.")
                used.add(block["id"])
            order.extend(b["id"] for b in blocks)
            parts.append((piece,cell,blocks))
        result.append((section,parts))
    for section,parts in result:
        for piece,cell,blocks in parts:
            if "query" in piece:
                ref = cells.get(piece["query"])
                need(ref and ref["id"]!=cell["id"] and (ref["query"]!="none" or ref["id"] in editorial),
                     "query_reference", "Unknown question, self-reference or missing editorial basis.")
            if cell["id"] in editorial:
                need(cell["query"]=="editorial","question_basis","Use the same question role for every excerpt.")
        need(all(sid in ids and sid != section["id"] for sid in section.get("see",[])),
             "cross_reference", "Unknown section reference.")
    all_ids = [b["id"] for c in cells.values() for b in c["blocks"]]
    need(plan["coverage"]=="selection" or len(used)==len(all_ids), "incomplete", "Plan omits saved content.")
    need(plan["mode"]!="original" or order==all_ids, "original_order", "Original mode keeps all cells in order.")
    if plan["mode"] == "query":
        # Titles, annotations and nesting may change. The automatic evidence grouping stays intact.
        expected = automatic(inv, "query")["sections"]
        key = lambda sections:[(s["id"],[(p["cell"],p.get("query")) for p in s["pieces"]]) for s in sections]
        need(key(plan["sections"]) == key(expected) and plan["coverage"]=="all",
             "query_order", "Use semantic or custom mode for a different grouping.")
    return result


def selection_map(inv, plan, resolved):
    """Save exact reading, cell, execution and operation coordinates independently."""
    entries = []
    for section, parts in resolved:
        for part, cell, blocks in parts:
            events = sorted(set(cell["events"]+cell["answers"]))
            entries.append(dict(section=section["id"], cell=cell["id"], number=cell["number"],
                                execution=cell["execution"], source=cell["sha256"],
                                query=part.get("query"), sequence=events,
                                blocks=[b["id"] for b in blocks],
                                outputs=[o["sha256"] for o in cell["outputs"]]))
    return dict(schema="wb.notebook.selection.v1", notebook=inv["notebook"], records=inv["records"],
                mode=plan["mode"], purpose=plan["purpose"], coverage=plan["coverage"], entries=entries)

