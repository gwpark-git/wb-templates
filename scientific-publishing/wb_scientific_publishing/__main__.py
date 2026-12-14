"""Explicit stages; never a global wb dispatcher."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .pipeline import create_plan, generate, inspect_source, plan_preview, render, validate
from .policy import PublicationError, Scope, save_json, load_json, no_symlinks
from .handoff import capture_completed_task
from .package import archive_package, serve


def main(*, preset=None):
    parser = argparse.ArgumentParser(prog="wb-publish")
    parser.add_argument("--quarto", default="quarto")
    commands = parser.add_subparsers(dest="command", required=True)
    from .notebook import cli as notebook_cli
    notebook_cli.register(commands)
    capture = commands.add_parser("capture", help="Capture selected outputs of an existing completed task")
    capture.add_argument("--root", action="append", required=True)
    capture.add_argument("--exclude-root", action="append", default=[])
    capture.add_argument("--store", required=True, help="Existing operator-selected task store")
    capture.add_argument("--task", required=True)
    capture.add_argument("--selection", required=True, help="Scoped JSON: artifacts, figures, review")
    capture.add_argument("--output", required=True)
    for name in ("inspect", "plan", "generate"):
        sub = commands.add_parser(name)
        sub.add_argument("--root", action="append", required=True)
        sub.add_argument("--exclude-root", action="append", default=[])
        if name in ("inspect", "plan"):
            sub.add_argument("--source", required=True)
            sub.add_argument("--instructions", help="Explicit sidecar JSON fields")
        if name == "plan":
            sub.add_argument("--output", required=True)
            sub.add_argument("--decisions", help="Current agent's instruction-resolution JSON")
            sub.add_argument("--interactions", help="Declared HTML/static alternatives JSON")
        if name == "generate":
            sub.add_argument("--plan", required=True)
            sub.add_argument("--output", required=True)
    for name in ("render", "validate", "preview", "package"):
        sub = commands.add_parser(name)
        sub.add_argument("--package", required=True)
        if name == "render":
            sub.add_argument("--format", action="append", choices=("revealjs", "pptx", "html"))
        if name == "preview":
            sub.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
            sub.add_argument("--port", type=int, default=8000)
        if name == "package": sub.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        if args.command == "notebook":
            print(json.dumps(notebook_cli.dispatch(args),ensure_ascii=False,indent=2))
            return 0
        if args.command in ("inspect", "plan", "generate", "capture"):
            scope = Scope(args.root, args.exclude_root)
        if args.command == "capture":
            selected = scope.path(args.selection)
            selection = json.loads(scope.read(selected))
            if not isinstance(selection, dict) or set(selection) != {"artifacts", "figures", "review"}:
                raise PublicationError("invalid_selection", "Selection accepts artifacts, figures and review only.")
            figures = []
            for item in selection["figures"]:
                if not isinstance(item, dict) or set(item) != {"id", "path", "caption"}:
                    raise PublicationError("invalid_figure", "CLI figures need id, relative path and caption.")
                figures.append(dict(item, path=selected.parent / item["path"]))
            store = no_symlinks(args.store)
            if not store.is_dir():
                raise PublicationError("missing_store", "Select an existing completed-task store.")
            try:
                from wb_interactive import LocalClient, ProtocolError
            except ImportError as error:
                raise PublicationError("dependency_unavailable", "Install the selected wb-agent-interface0.2.x for capture.") from error
            client = LocalClient(store, allowed_operations=(), start_workers=False)
            try:
                result = capture_completed_task(client, args.task, args.output, artifact_ids=selection["artifacts"],
                    figures=figures, review=selection["review"], file_scope=scope, protected_roots=[store])
            except ProtocolError as error:
                raise PublicationError(error.code, error.message) from error
            print(result)
        elif args.command == "inspect":
            override = json.loads(scope.read(args.instructions)) if args.instructions else None
            if preset: override = {**preset, **(override or {})}
            result = inspect_source(args.source, scope, args.quarto, override)
            result.pop("_embedded", None)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "plan":
            override = json.loads(scope.read(args.instructions)) if args.instructions else None
            if preset: override = {**preset, **(override or {})}
            decisions = json.loads(scope.read(args.decisions)) if args.decisions else None
            interactions = json.loads(scope.read(args.interactions)) if args.interactions else None
            result = create_plan(args.source, scope, args.quarto, override=override,
                                 decisions=decisions, interactions=interactions)
            target = scope.output_path(args.output)
            if target.exists():
                raise PublicationError("output_exists", "Use a new plan path.")
            target.parent.mkdir(parents=True, exist_ok=True)
            save_json(target, result)
            print(plan_preview(result))
        elif args.command == "generate":
            plan = load_json(args.plan)
            print(generate(plan, scope, args.quarto, args.output))
        elif args.command == "render":
            result = render(args.package, args.quarto, args.format)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result["status"] != "PASS":
                return 1
        elif args.command == "preview":
            serve(args.package, host=args.host, port=args.port)
        elif args.command == "package":
            print(archive_package(args.package, args.output))
        else:
            result = validate(args.package)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result["status"] != "PASS":
                return 1
    except (PublicationError, json.JSONDecodeError) as error:
        print(json.dumps({"status": "ERROR", "code": getattr(error, "code", "invalid_json"),
                          "message": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
