#!/usr/bin/env python3
"""Project reviewed decisions into a reader guide and selected drawings. No in-place edits."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).absolute().parent
sys.path.insert(0, str(HERE.parent))
from wb_documentation.engine import member_path, read_bytes, safe_path

EDITION = "2.0.0"
INTRO = {
    "wb-plugins": ("Who can act on a request?",
        "Follow one research request from the original words to an authorized result. "
        "Check the writer, the information a reviewer can see and the point where work must stop."),
    "wb-templates": ("What can I reuse?",
        "Choose a saved result, an offline example or an interface for a new calculation. "
        "Check which assumptions and source records must travel with the output."),
    "wb-applications": ("Where will my question go?",
        "Start with a saved page, a question for an independent model or a managed study. "
        "Trace the selected data to the recipient and find the original operation if its reply disappears."),
}
# Input metadata must remain inert in both Markdown and Mermaid. Neither supports user directives here.
KEY = re.compile(r"[a-z][a-z0-9-]{0,62}")
LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9 ,.'?!_()/+:-]{0,50}")
PROSE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9 ,.'?!_()/+:%-]{0,850}")
DOCUMENT = re.compile(r"(?:[a-zA-Z0-9][a-zA-Z0-9._-]*/){0,6}[a-zA-Z0-9][a-zA-Z0-9_.-]*\.(?:org|md|html|py|json|txt)")
ENTRY = re.compile(r"(?:(?:[a-z][a-z0-9-]*)/){0,3}(?:README|WORKFLOW|SECURITY)\.md")
MARKER = re.compile(r"^<!-- wb:diagram ([a-z0-9-]+) -->$", re.M)
END = "<!-- /wb:diagram -->"


def require(condition, reason):
    """Report one failed invariant and exit before creating a candidate."""
    if not condition:
        raise ValueError(reason)


def load_owner(directory):
    """Import the operator-selected local helper only. Records never select executable code."""
    scripts = member_path(safe_path(directory), "scripts")
    module = member_path(scripts, "wb_ontology/__init__.py")
    require(module.is_file(), "Supply the reviewed wb-ontology source package")
    sys.path.insert(0, str(scripts))
    import wb_ontology as api
    require(Path(api.__file__) == module and api.VERSION == "0.1.1", "Verify the selected ontology reader")
    return api


def membership(root, name, api):
    """Map real catalog entries to document directories without following application aliases."""
    filename = {"wb-plugins": ".agents/plugins/marketplace.json",
                "wb-templates": "templates.json", "wb-applications": "applications.json"}[name]
    meta = api.load(member_path(root, filename))
    require(meta["name"] == name, "Wrong collection for these records")
    if name == "wb-plugins":
        rows = []
        for p in meta["plugins"]:
            key = p["name"]
            path = p["source"]["path"].removeprefix("./")
            require(KEY.fullmatch(key) and key == path and p["source"]["source"] == "local",
                    "Expected a direct local plugin source")
            manifests = [api.load(member_path(root, path + "/" + f))
                         for f in ("plugin.json", ".codex-plugin/plugin.json")]
            versions = {m["version"] for m in manifests}
            require(len(versions) == 1 and all(m["name"] == key for m in manifests),
                    "Resolve plugin manifest disagreement for " + key)
            rows.append((key, (path, versions.pop())))
    elif name == "wb-applications" and meta.get("schema") == "wb.public-applications.catalog.v1":
        # The portable catalog keeps the Client, Notebook candidate and kit guide
        # under separate owners. Put the diagrams in the collection, outside
        # the independently verified payloads. Validate each actual entry first.
        rows = []
        for group in ("applications", "local_candidates", "support_components"):
            for p in meta[group]:
                key, path = p["id"], p["path"]
                require(KEY.fullmatch(key) and KEY.fullmatch(path), "Check the public component path")
                entry = p.get("entry", "README.md")
                require(entry == "README.md" and member_path(root, path + "/" + entry).is_file(),
                        "Missing public component entry for " + key)
                versions = {p[field] for field in ("version", "working_version", "documented_version")
                            if field in p}
                require(len(versions) == 1 or (not versions and group == "support_components"),
                        "Check public catalog edition for " + key)
                rows.append((key, (".", next(iter(versions), None))))
    else:
        entries = meta["templates"] if name == "wb-templates" else meta["applications"] + meta["support_components"]
        rows = []
        for p in entries:
            path = p.get("development_owner", p["path"])
            # The Studio link points to another owner. Its illustration stays in the collection.
            if name == "wb-applications" and p["id"] == "wb-studio":
                path = "."
            rows.append((p["id"], (path, p.get("version"))))
    require(len(rows) == len(dict(rows)) and all(KEY.fullmatch(k) for k, _ in rows),
            "Check catalog identifiers")
    return dict(rows)


def diagram(sheet, nodes, edges, captions):
    """Validate all paths, including adverse branches. Draw only the selected views."""
    key = sheet["id"]
    first = sheet["first"]
    draw = sheet["display"] != "text"
    if not draw and not edges and len(nodes) == 1:
        # A fact with a cited basis needs no invented transition.
        require(first in nodes and first.startswith(key+".") and KEY.fullmatch(first[len(key)+1:])
                and nodes[first]["kind"] in ("record", "result", "stop")
                and LABEL.fullmatch(nodes[first]["label"]), key + " needs a cited fact")
        return None
    require(2 <= len(nodes) <= 16 and len(edges) <= 26 and first == next(iter(nodes)),
            key + " needs a bounded graph with the declared start first")
    symbols = {}
    lines = ["flowchart TD", "    accTitle: " + sheet["title"]] if draw else []
    for node, item in nodes.items():
        local = node.removeprefix(key + ".")
        require(node.startswith(key + ".") and KEY.fullmatch(local), "Unexpected node ID " + node)
        label = item["label"]
        require(LABEL.fullmatch(label), key + " has an unsafe or long label " + label)
        if draw:
            symbols[node] = "n_" + local.replace("-", "_")
            border = {"gate": "{}", "choice": "{}"}.get(item["kind"], "[]")
            lines.append(f'    {symbols[node]}{border[0]}"{label}"{border[1]}')
    out = defaultdict(list)
    for edge in edges:
        a, b = edge["subject"], edge["object"]
        require(a in nodes and b in nodes, key + " has a foreign endpoint")
        caption = captions.get(edge["id"], "")
        require(not caption or (LABEL.fullmatch(caption) and len(caption) <= 30), "Invalid branch label")
        out[a].append((edge["predicate"], caption, b))
        if draw:
            tag = f"|{caption}|" if caption else ""
            lines.append(f"    {symbols[a]} -->{tag} {symbols[b]}")
    todo = [first]
    seen = set()
    while todo:
        node = todo.pop()
        if node in seen:
            continue
        seen.add(node)
        kind = nodes[node]["kind"]
        branches = out[node]
        words = [caption.casefold() for _, caption, _ in branches]
        if kind == "gate":
            require(sorted(r[0] for r in branches) == ["fails", "passes"], node + " needs pass and refusal")
            for pred, caption, _ in branches:
                require(caption == ("Yes" if pred == "passes" else "No"), node + " has a reversed caption")
        if kind == "choice" or len(branches) > 1:
            require(len({b for _, _, b in branches}) == len(branches), node + " repeats a destination")
            require(len(branches) >= 2 and all(words) and len(set(words)) == len(words),
                    node + " needs distinct captions")
        require(branches or kind in ("result", "stop"), node + " has no outcome")
        todo.extend(b for _, _, b in branches)
    require(set(nodes) == seen, key + " contains unreachable steps")
    # Reachability from the start alone would accept a closed loop with no exit.
    ends = {n for n in nodes if not out[n]}
    for _ in nodes:
        ends.update(n for n, routes in out.items() if any(b in ends for _, _, b in routes))
    require(seen == ends, key + " contains a route with no exit")
    return "\n".join(lines) + "\n" if draw else None


def block(key, graph):
    """Use a byte-identical fenced copy. No external includes or relative JavaScript."""
    return f"<!-- wb:diagram {key} -->\n```mermaid\n{graph}```\n{END}"


def replace(text, key, graph):
    """Change one named fence only, never neighboring user text."""
    start = f"<!-- wb:diagram {key} -->"
    require(text.count(start) == 1, "Expected one Markdown placement for " + key)
    head, tail = text.split(start)
    old, end, rest = tail.partition(END)
    lines = old.split("\n")
    intact = (len(lines) >= 5 and lines[:2] == ["", "```mermaid"] and lines[-2:] == ["```", ""]
              and all("```" not in line and "<!--" not in line and "\r" not in line for line in lines[2:-2]))
    require(end and (old == "\n" or intact), "Malformed diagram marker or unexpected content for " + key)
    return head + block(key, graph) + rest


def anchor(title):
    """Match GitHub's automatic identifiers for these short ASCII questions."""
    return re.sub(r"[^a-z0-9 -]", "", title.lower()).replace(" ", "-")


def guide(name, rows, scopes, graphs):
    """Group reader decisions and preserve ordinary Markdown heading targets on GitHub."""
    title, summary = INTRO[name]
    parts = [f"# {title}", "[AI-generated text](#ai-generation-details)",
             f"{name} · Guide {EDITION} · 26 December 2026 · Project direction by Gunwoo Park",
             summary, "[Collection](README.md) · [Terminal examples](SCRIPTS.md) · "
             "[Offline guide](WORKFLOWS.html) · [Edit this guide](#edit-this-guide)",
             "## Find a decision"]
    if name == "wb-plugins":
        parts.insert(-1, "Read the [security guide](wb-security-intake/SECURITY.md) for Docker sbx, MCP, OAuth, "
                     "Profile authority and recovery. [Read the security guide offline](wb-security-intake/SECURITY.html).")
    groups = defaultdict(list)
    for row in rows:
        groups[row["section"]].append(row)
    for group, members in groups.items():
        parts.append(f"**{group}**\n\n" + "\n".join(
            f"- [{row['title']}](#{anchor(row['title'])})" for row in members))
    parts.append("Check the purpose, limit and owner before acting. Only the responsible person "
                 "or service can authorize the action.")
    for row in rows:
        key = row["id"]
        scope = scopes[key]
        owner = row["source"]
        links = []
        if Path(row["entry"]).name == "SECURITY.md":
            owner = row["entry"] + "#" + anchor(row["title"])
        links.append(f"[Owner guide]({owner})")
        parts += ["## " + row["title"], f"**{row['component']}** · {row['edition']}", scope["purpose"]]
        if row["display"] == "guide":
            path, graph = graphs[key]
            parts.append(block(key, graph))
            links.append(f"[Mermaid source]({path})")
        elif row["display"] == "entry" and not owner.startswith(row["entry"]):
            links.append(f"[Diagram in the package]({row['entry']})")
        links.append("[All decisions](#find-a-decision)")
        parts += [scope["limit"], " · ".join(links)]
    parts += ["## Edit this guide",
              "Find the question and its source edition in the [operational records](diagrams/records.json). "
              "Correct the rule with the owner. Use text unless a diagram makes a difficult decision easier. "
              "Rebuild with the documentation template and the reviewed wb-ontology reader. "
              "Compare the candidate with the source and inspect the offline page before replacing a copy.",
              "## Author and project information",
              "Gunwoo Park is the author and Project Director of [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench).",
              "## AI generation details",
              "OpenAI Codex (GPT-6) assisted with the English explanations and local checks. "
              "A site must verify its own configuration and permissions.",
              "## Software citations and license records",
              "| Material | Citation or notice to retain |\n|---|---|\n"
              "| **wb documentation and wb-ontology** | Gunwoo Park. The documentation template 1.3.0 projects "
              "operational records checked with wb-ontology 0.1.1. Retain the [project license](LICENSE) and separate component notices. |\n"
              "| **Local tools** | CPython 3.13.5 checked the records. Pandoc 3.6.3 converted Markdown. "
              "Keep the PSF and GPL notices respectively with any redistributed tools. |\n"
              "| **Offline reader** | Node.js 24.22.2 and Playwright Core 1.65.0 drove Chromium 156.0.8078.79 "
              "to prepare the local page. Retain the Node MIT, Playwright Apache 2.0 and Chromium BSD and third-party "
              "notices if redistributing the tools. |"]
    if any(row["display"] == "guide" for row in rows):
        parts[-1] += ("\n| **Drawings** | Mermaid 11.6.0 from Quarto 1.8.26 created static SVG. "
                      "Keep the MIT notice with the renderer. GitHub selects its own renderer. |")
    return "\n\n".join(parts) + "\n"


def project(root, api, *, candidate=False):
    """Join the catalog and the typed reader, then prepare a complete in-memory candidate."""
    root = safe_path(root)
    template = api.load(HERE / "template.json")
    records = api.load(member_path(root, "diagrams/records.json"))
    model = api.Model(template, records)
    reading = api.Reading(model)
    name = records["project"]
    require(name in INTRO, "Unknown wb collection")
    catalog = membership(root, name, api)
    sheets = records["tables"]["sheets"]
    ids = {s["id"] for s in sheets}
    require(ids == set(records["scopes"]) and len(ids) == len(sheets) <= 128, "Inconsistent sheet list")
    require(sheets and sheets[0]["component"] == name, "Begin with a collection overview")
    supplements = [s for s in sheets if Path(s["entry"]).name == "SECURITY.md"]
    require(all(s["component"] == "wb-security-intake" and s["id"] != s["component"]
                and name == "wb-plugins" for s in supplements), "Unexpected security guide placement")
    require(Counter(s["component"] for s in sheets if s["component"] != name and s not in supplements)
            == Counter(catalog.keys()),
            "Missing, duplicate or unexpected catalog member")
    require(len({anchor(s["title"]) for s in sheets}) == len(ids), "Duplicate heading")
    require(all(v == "observed" for v in reading.states.values()), "Resolve unavailable sources first")
    require(set(model.questions) == {k + ".review" for k in ids}, "Expected one evidence question per sheet")
    require(all(a["evidence_complete"] and a["status"] == "review" for a in reading.results.values()),
            "Resolve the recorded evidence first")
    captions = {row["edge"]: row["label"] for row in records["tables"]["captions"]}
    require(captions.keys() <= model.links.keys() and len(captions) == len(records["tables"]["captions"]),
            "Each caption needs a distinct directed link")
    require(all(x["scope"] in ids for x in model.entries.values()), "Every record needs a declared question")
    graphs, files, placements = {}, {}, defaultdict(set)
    for s in sheets:
        key, component, entry = s["id"], s["component"], s["entry"]
        require(s["display"] in ("text", "guide", "entry"), "Choose text, guide or entry for " + key)
        require(KEY.fullmatch(key) and KEY.fullmatch(component), "Unsafe sheet identifier")
        require(component == name or key == component or s in supplements, "Use the catalog ID for " + component)
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]*\??", s["title"])
                and all(PROSE.fullmatch(x) for x in (s["section"], s["edition"],
                                                      *records["scopes"][key].values())), "Unsafe prose in " + key)
        directory, version = catalog.get(component, (".", None))
        require(version == s["edition"] if version is not None else
                re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s["edition"]),
                "Check catalog edition for " + component)
        require(ENTRY.fullmatch(entry) and str(Path(entry).parent) == directory,
                "Entry does not belong to this component " + key)
        require(DOCUMENT.fullmatch(s["source"]), "Expected a relative owner source for " + key)
        require(member_path(root, s["source"]).is_file(), "Missing owner " + s["source"])
        nodes = {a: b for a, b in model.items.items() if b["scope"] == key}
        edges = [e for e in model.links.values() if e["scope"] == key]
        q = model.questions[key + ".review"]
        expected = {e["id"]: "restriction" if e["predicate"] == "fails" else "basis" for e in edges}
        if not edges and len(nodes) == 1 and s["display"] == "text":
            expected = {s["first"]: "basis"}
        require({u["ref"]: u["role"] for u in q["uses"]} == expected and len(q["uses"]) == len(expected),
                "All routes including refusals must be reviewed in " + key)
        for r in [*nodes.values(), *edges, q]:
            require((r["owner"], r["source"], r["revision"]) == (component, s["source"], s["edition"]),
                    "Check owner and edition in " + key)
        require(q["text"] == s["title"] and q["limit"] == records["scopes"][key]["limit"],
                "Review the decision and scope for " + key)
        if s in supplements:
            require(s["edition"] == next(r["edition"] for r in sheets if r["id"] == component),
                    "The security supplement must match its component")
        graph = diagram(s, nodes, edges, captions)
        path = str(Path(entry).parent / "diagrams" / (key + ".mmd"))
        keys = placements[entry]  # Even a plain entry must be present and free of obsolete markers.
        if graph is None:
            if not candidate:
                require(not member_path(root, path).exists(), "Review unselected drawing " + path)
            continue
        graphs[key] = (path, graph)
        files[path] = graph
        if s["display"] == "entry":
            keys.add(key)
    files["WORKFLOWS.md"] = guide(name, sheets, records["scopes"], graphs)
    for entry, keys in placements.items():
        doc = read_bytes(member_path(root, entry)).decode("utf-8")
        require(doc.strip() and Counter(MARKER.findall(doc)) == Counter(keys)
                and doc.count("<!-- wb:diagram ") == doc.count(END) == len(keys),
                "Review placements in " + entry)
        for key in sorted(keys):
            doc = replace(doc, key, graphs[key][1])
        if entry.endswith("/SECURITY.md"):
            for sheet in supplements:
                key = sheet["id"]
                title = "## " + sheet["title"] + "\n"
                section = doc.partition(title)[2].split("\n## ", 1)[0]
                require(doc.count(title) == 1 and section.strip(), "Check security heading for " + key)
                if key in keys:
                    require(block(key, graphs[key][1]) in section, "Check security heading for " + key)
        if keys or entry.endswith("/SECURITY.md"):
            files[entry] = doc
    return files, len(sheets), len(catalog)


def main():
    """Check selected files by default. Write only to a new directory outside the source."""
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("collection", type=Path, help="Local development collection")
    p.add_argument("--ontology", required=True, type=Path, help="Trusted wb-ontology 0.1.1 package to import")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="New candidate directory. Omit to check the current files")
    mode.add_argument("--reader", nargs="?", const="workflows", choices=("workflows", "security"),
                      help="Check first and emit one guide for the offline renderer")
    args = p.parse_args()
    require(not any(".." in p.parts for p in (args.collection, args.ontology, args.output) if p),
            "Use physical paths without parent traversal")
    root = safe_path(args.collection)
    files, count, size = project(root, load_owner(args.ontology), candidate=bool(args.output))
    if args.output:
        dest = safe_path(args.output)
        require(not dest.is_relative_to(root) and not dest.is_relative_to(HERE.parent)
                and not dest.is_relative_to(safe_path(args.ontology)), "Keep candidate outside the inputs")
        dest.mkdir(mode=0o700, exist_ok=False)
        for key, text in files.items():
            f = member_path(dest, key)
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("xb") as stream:
                stream.write(text.encode("utf-8"))
    else:
        stale = [k for k, v in files.items() if read_bytes(member_path(root, k)) != v.encode("utf-8")]
        require(not stale, "Refresh " + ", ".join(stale))
    if args.reader:
        which = "WORKFLOWS.md" if args.reader == "workflows" else "wb-security-intake/SECURITY.md"
        require(which in files, "This collection has no such guide")
        sys.stdout.buffer.write(files[which].encode("utf-8"))
        return
    print(json.dumps(dict(mode="candidate" if args.output else "checked", questions=count, components=size,
                          diagrams=sum(name.endswith(".mmd") for name in files),
                          files=len(files), guide_sha256=hashlib.sha256(files["WORKFLOWS.md"].encode()).hexdigest())))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, AttributeError, OSError, ImportError) as error:
        sys.exit(f"Review required. {error}")
