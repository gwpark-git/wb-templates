"""A new output directory per invocation. Never run a supplied project or cell."""
from __future__ import annotations

import json
from pathlib import Path
import platform
import re
import shutil
import tempfile

from .. import __version__
from ..policy import Scope, PublicationError, command, digest, canonical, no_symlinks, save_json
from .extract import decode, extract, need, outline, portable, SHA
from .plan import automatic, resolve, selection_map
from .reader import assemble, verify, release_guard
from . import editorial, pages, registers
from .plan import text


def register(commands):
    group = commands.add_parser("notebook", help="Read a saved notebook without executing it")
    tasks = group.add_subparsers(dest="step", required=True)
    for name in ("extract","build"):
        task = tasks.add_parser(name)
        task.add_argument("--root", action="append", required=True, help="Permitted input directory, repeatable")
        task.add_argument("--exclude-root", action="append", default=[])
        task.add_argument("--source", required=True)
        task.add_argument("--alias", default="", help="Optional researcher abbreviation to aid classification")
        task.add_argument("--records", help="Optional scoped event projection, never the full ledger")
        task.add_argument("--output", required=True, help="New directory outside all input roots")
        if name=="extract":
            task.add_argument("--previous", help="Earlier inventory to compare")
            task.add_argument("--save-widget-state",action="store_true",help="Save private inert model data")
        else:
            group = task.add_mutually_exclusive_group()
            group.add_argument("--plan", help="Pinned editorial plan")
            group.add_argument("--mode", choices=("original","query","outline"), help="Automatic plan")
            group.add_argument("--tree", help="Reviewed compact section tree from extract")
            task.add_argument("--labels",help="Optional edited link names keyed by anchor ID")
            task.add_argument("--multipage",action="store_true",help="Also emit linked chapters")
            task.add_argument("--pdf",action="store_true",help="Also print the static reading")
            task.add_argument("--github",action="store_true",help="Also create a private README.md and relative images from the generated QMD")
            task.add_argument("--chromium",help="Trusted Chromium executable for PDF or GitHub figures")
            task.add_argument("--view",choices=("static","interactive"),default="static")
            task.add_argument("--panels", action="append", help="Reviewed numeric panel data, one file per code cell")
            task.add_argument("--credits", help="Optional plain edition credits and notices")
            task.add_argument("--audience",choices=("private","public"),default="private")
            task.add_argument("--release",help="Separate exact public candidate review")
            for name in ("queries","outputs","code"):
                task.add_argument("--hide-"+name, action="store_true")
    check = tasks.add_parser("check",help="Check a built edition against its receipt without executing it")
    check.add_argument("--edition",required=True)
    check.add_argument("--digest",help="Expected SHA-256 of manifest.json for an external comparison")


def _extract(args, scope, inv, target):
    previous = decode(scope.read(args.previous,96*1024**2)) if args.previous else None
    brief = outline(inv,previous)
    save_json(target/"inventory.json",portable(inv))
    save_json(target/"outline.json",brief)
    for mode in ("original","query"):
        save_json(target/(mode+".json"),automatic(inv,mode))
    if any(not editorial.blank(c) for c in inv["cells"].values()):
        proposal=editorial.draft(inv)
        save_json(target/"tree.json",editorial.compact(inv,proposal))
        save_json(target/"review.json",editorial.review(inv,proposal))
    if args.save_widget_state and inv["_state"]:
        save_json(target/"widget-state.private.json",inv["_state"])
    for name,data in inv["_assets"].items():
        (target/"assets").mkdir(exist_ok=True)
        (target/"assets"/name).write_bytes(data)
    return dict(task="extract",notebook=inv["notebook"],cells=len(inv["cells"]),
                records=inv["records"],changes=brief.get("changes"))


def _build(args, scope, inv, target):
    read = lambda path: decode(scope.read(path))
    plan = (read(args.plan) if args.plan else editorial.expand(inv,read(args.tree)) if args.tree
            else editorial.draft(inv) if args.mode=="outline" else automatic(inv,args.mode or "original"))
    labels = read(args.labels) if args.labels else {}
    need(isinstance(labels,dict) and len(labels)<=8192 and all(text(x,140) for x in labels.values()),
         "labels","Use plain link names keyed by reading anchor.")
    resolved = resolve(inv,plan)
    visible = {k:not getattr(args,"hide_"+k) for k in ("code","queries","outputs")}
    credits = read(args.credits) if args.credits else {}
    public = args.audience=="public"
    github = getattr(args,"github",False)
    need(not github or (not public and not args.panels and args.view=="static"),
         "github_scope","Use GitHub Markdown with a private static reading and no panel reconstructions.")
    need(public==bool(args.release),"release","Public candidates require separate review. Private builds omit it.")
    if public:
        need(not labels and not inv.get("cues") and not args.tree and not args.pdf and not args.multipage,
             "release","The reviewed public path is limited to a single static HTML selection.")
        release_guard(inv,plan,resolved,read(args.release),visible,args.panels,args.view)
    board = []
    if args.panels:
        from .panels import validate_panel
        need(visible["outputs"], "panel_visibility", "A saved panel requires visible output.")
        need(len(args.panels)<=16,"panel_limit","Use up to 16 selected display cells per edition.")
        board = [validate_panel(read(item),inv) for item in args.panels]
        need(len({p["cell"] for p in board})==len(board) and len(canonical(board).encode())<=32*1024**2,
             "panel_selection","Choose distinct code cells within the data budget.")
    cues = editorial.choose_views(inv,board) if not public else []
    q = args.quarto
    if "/" in q:
        q = str(Path(q).absolute())
    # The receiver may be a numeric UID without a login directory. Give
    # version discovery the same private cache as parsing and rendering.
    with tempfile.TemporaryDirectory(prefix="wb-tool-versions-") as tools:
        versions = (command([q,"--version"],cwd=tools).stdout.strip(),
                    command([q,"pandoc","--version"],cwd=tools).stdout.splitlines()[0].split()[1],
                    platform.python_version(),q)
    body,files,expected = assemble(inv,plan,resolved,args.view,visible,versions,credits,board,public,labels,cues)
    # Discard surrounding project files, filters and inherited project settings.
    # This fixed, temporary project contains only generated inputs.
    with tempfile.TemporaryDirectory(prefix="wb-notebook-quarto-") as work:
        work = Path(work)
        (work/"_quarto.yml").write_text("project:\n  type: default\n",encoding="utf-8")
        (work/"note.qmd").write_text(body,encoding="utf-8")
        for name,data in files.items():
            (work/name).parent.mkdir(exist_ok=True)
            (work/name).write_bytes(data)
        command([q,"render","note.qmd","--no-execute","--to","html"],cwd=work)
        rendered = (work/"note.html").read_text(encoding="utf-8")
        from .equations import locate
        rendered=locate(registers.normalize_enclosures(rendered),expected["displays"])
        proof = verify(rendered,expected,board,args.view)
        if github:
            from .github import write_readme
            proof["github"]=write_readme(q,body,files,work,plan["title"],args.chromium)
            shutil.copyfile(work/"README.md",target/"README.md")
        (work/"note.html").write_text(rendered,encoding="utf-8")
        if args.multipage:
            parts=pages.chapters(rendered,inv,resolved)
            proof["pages"]={"start":next(iter(parts)),"chapters":len(parts),"links":pages.check_pages(parts)}
            for name,data in parts.items():
                (target/name).write_text(data,encoding="utf-8")
        if args.pdf:
            from .pdf import print_pdf
            proof["pdf"]=print_pdf(rendered,target/"note.pdf",args.chromium)
        for name in ["note.qmd","note.html",*files]:
            (target/name).parent.mkdir(exist_ok=True)
            shutil.copyfile(work/name,target/name)
    if not public:
        save_json(target/"selection.json",selection_map(inv,plan,resolved))
        save_json(target/"indexes.json",dict(equations=expected["equations"],displays=expected["displays"],labels=labels,views=cues))
        save_json(target/"plan.json",plan)
    return dict(task="build", audience=args.audience, view=args.view, visibility=visible, plan=digest(canonical(plan)),
                notebook=inv["notebook"], records=inv["records"], controls=bool(board and args.view=="interactive"),
                panels=digest(canonical(board)) if board else None, versions=versions[:3],
                verification=proof, executed_cells=False)


def _check(args):
    directory=no_symlinks(args.edition)
    scope=Scope([directory])
    raw=scope.read(directory/"manifest.json")
    need(not args.digest or digest(raw)==args.digest, "manifest_changed","The external digest differs.")
    manifest=decode(raw)
    need(isinstance(manifest,dict) and manifest.get("schema")=="wb.notebook.edition.v1"
         and isinstance(manifest.get("files"),dict) and manifest["files"],
         "invalid_receipt","Expected a notebook edition manifest.")
    # Inspect member names only. An unexpected sibling is never opened.
    top = {p.name for p in directory.iterdir()}
    wanted = {name.split("/")[0] for name in manifest["files"]} | {"manifest.json"}
    need(top==wanted,"unexpected_member","This directory contains unexpected or missing members.")
    if "assets" in top:
        assets = scope.path(directory/"assets")
        need({"assets/"+p.name for p in assets.iterdir()}==
             {n for n in manifest["files"] if n.startswith("assets/")},
             "unexpected_member","Saved asset list differs.")
    for name,sha in manifest["files"].items():
        need(name in {"inventory.json","outline.json","original.json","query.json","widget-state.private.json",
                      "plan.json","selection.json","note.qmd","note.html","reader.css","controls.html",
                      "tree.json","review.json","indexes.json","note.pdf","README.md"} or pages.NAME.fullmatch(name)
             or (name.startswith("assets/saved-") and name.endswith((".png",".jpg",".svg"))
                 and SHA.fullmatch(Path(name).stem[6:]) and name.count("/")==1),
             "invalid_member","Unexpected edition member.")
        need(digest(scope.read(directory/name,96*1024**2))==sha,"changed_member","An edition member changed.")
    return dict(status="matched edition files", manifest=digest(raw), externally_pinned=bool(args.digest))


def run(args):
    if args.step=="check":
        return _check(args)
    scope=Scope(args.root,args.exclude_root)
    path=scope.output_path(args.output)
    need(not path.exists() and not any(path==x or path.is_relative_to(x) for x in scope.excluded),
         "output_exists","Choose a fresh permitted output path.")
    inv=extract(scope,args.source,args.quarto,args.records,researcher=args.alias)
    path.parent.mkdir(parents=True,exist_ok=True)
    # Stage beside the destination, then publish only a completely verified edition.
    with tempfile.TemporaryDirectory(prefix=".notebook-",dir=path.parent) as tmp:
        target=Path(tmp)/"stage"
        target.mkdir(mode=0o700)
        info=(_extract if args.step=="extract" else _build)(args,scope,inv,target)
        files = {f.relative_to(target).as_posix():digest(f.read_bytes()) for f in sorted(target.rglob("*")) if f.is_file()}
        need(sum(f.stat().st_size for f in target.rglob("*") if f.is_file())<=128*1024**2,
             "large_edition","Use a smaller selection.")
        save_json(target/"manifest.json",dict(schema="wb.notebook.edition.v1",publisher=__version__,files=files,**info))
        receipt=digest((target/"manifest.json").read_bytes())
        need(not path.exists() and not path.is_symlink(),"output_exists","Destination changed.")
        target.rename(path)
    return dict(status="created", manifest=receipt, **info)


def dispatch(args):
    try:
        return run(args)
    except PublicationError:
        raise
    except (ValueError, KeyError, TypeError, OSError, AttributeError, IndexError, RecursionError, OverflowError) as error:
        raise PublicationError("invalid_notebook_input","Check the selected inputs and output directory.") from error

