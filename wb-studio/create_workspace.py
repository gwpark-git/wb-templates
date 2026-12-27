#!/usr/bin/env python3
"""Create a NEW synthetic wb-studio workspace. No application is started.

Python 3.11+, POSIX. Standard library only; no network, imports from the
application, source execution, credentials, dependencies or subprocesses.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re

VERSION = "0.4.1"


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def payloads(identity="studio-example", label="wb-studio · synthetic workspace"):
    """Only these fixed routes and bounded scalar fields enter the new workspace."""
    if not isinstance(identity, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", identity):
        raise ValueError("ID must be 1–64 lowercase letters/digits/hyphens, starting with a letter")
    if not isinstance(label, str) or not 1 <= len(label) <= 120 or any(ord(c) < 32 for c in label):
        raise ValueError("Label must contain 1–120 printable characters")
    config = {
        "id": identity, "label": label,
        "workspace_templates": "workspace-templates.json",
        "workspace_template_mapping": {"example": "research"},
        "documents": [{"id": "doc:welcome", "path": "documents/WELCOME.org", "label": "Start with a synthetic note", "profile": "example", "editable": False}],
        "metadata": [
            {"id": "profile:example", "path": "metadata/profile.json", "label": "Example Profile — saved context", "kind": "profile"},
            {"id": "task:review", "path": "metadata/task.json", "label": "Review the synthetic note", "kind": "task", "profile": "example"},
            {"id": "validation:example", "path": "metadata/validation.json", "label": "Illustrative validation record", "kind": "validation", "parent_id": "task:review"}],
        "publications": [{"id": "publication:example", "kind": "publication", "path": "publications/example.html", "label": "Passive synthetic presentation", "profile": "example", "source_object_id": "doc:welcome", "allowed_script_hashes": []}],
        "file_scopes": [], "native_sessions": [], "quick_explanation": {"enabled": False}}
    files = {
        "config.json": json_text(config),
        "documents/WELCOME.org": """#+title: Synthetic wb-studio workspace
#+language: en

* Purpose
:PROPERTIES:
:CUSTOM_ID: synthetic-purpose
:END:
This note is synthetic. Source text remains separate from comments and context. No research result, real Profile, agent session or scientific engine is included.

* Review a passage
Select this sentence, add it to Context, and preview the exact source excerpt.

The illustrative relation $F = k x$ is a rendering fixture, not a physical claim. An [[#synthetic-purpose][internal heading link]] returns to the purpose.

* Inert source
Reading this block must never execute it:
#+begin_src python :eval never
raise RuntimeError("INERT_WB_STUDIO_FIXTURE")
#+end_src

* Next step
Read the creation kit's contract before registering your own sources.
""",
        "metadata/profile.json": json_text({"state": "SAVED", "task": "Synthetic context only; no real Session Profile is created", "runtime": "unknown"}),
        "metadata/task.json": json_text({"state": "PLANNED", "task": "Review the synthetic note; this stored text schedules no work", "runtime": "unknown"}),
        "metadata/validation.json": json_text({"status": "illustrative", "task": "Synthetic record only; no scientific or integration check is asserted", "passed": False, "tests_run": 0}),
        "publications/example.html": """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Synthetic presentation</title></head>
<body><section id="synthetic-introduction"><h1>A source and its presentation</h1>
<p>This is a passive synthetic publication. Its source is WELCOME.org.</p>
</section><section id="synthetic-boundaries"><h2>Explicit boundaries</h2>
<p>No JavaScript, remote assets, provider calls or scientific execution.</p></section></body></html>
""",
        "WORKSPACE.org": """#+title: New wb-studio workspace — operator entry
#+language: en

* What was created
config.json registers synthetic documents, reported metadata, five declarative Workspace Templates and passive HTML. workspace-templates.json owns the local presentation catalog; it selects no Agent Profile or execution permission. All registered paths are relative to this workspace. No application, Session Profile, state database, token, engine, provider or running service was created.

* Inspect the recipe
Open recipe.json. Each listed SHA-256 digest describes a generated file. Check the hash before registering or editing it. The five template choices select presentation metadata. Live enrollment and service startup require separate decisions by the receiving operator. This workspace has no active grants.

* Retention
Keep source/config.json and your notes under their actual owners. Application SQLite, source backups, saved conversations and tokens are private durable state; they must not be treated as disposable frontend build output.
"""}
    # One maintained declarative catalog, copied as inert data. Open the known
    # package asset without following any source/destination symlink.
    directory = open_directory(Path(__file__).absolute().parent)
    try:
        descriptor = os.open('workspace-templates.json', os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        with os.fdopen(descriptor, 'r', encoding='utf-8') as stream:
            catalog = stream.read(100001)
    finally:
        os.close(directory)
    if len(catalog) > 100000:
        raise ValueError('Packaged Workspace Templates exceed the bounded catalog size')
    parsed = json.loads(catalog)
    if ({t.get('id') for t in parsed.get('templates', [])} != {'management', 'agentic-ai', 'research', 'career', 'desktop-publishing'}):
        raise ValueError('The five packaged Workspace Templates are required')
    files['workspace-templates.json'] = catalog
    files['resource-accounting.json'] = json_text({
        "schema": "wb.accounting-policy.v1", "scope": "workspace", "include_descendant_directories": True})
    welcome = "documents/WELCOME.org"
    files["knowledge-selection.json"] = json_text({
        "schema":"wb.knowledge-selection.v1", "sources":[{
            "id":"welcome", "owner":"workspace", "path":welcome, "related":[],
            "sha256":hashlib.sha256(files[welcome].encode()).hexdigest()}]})
    recipe = {
        "schema": "wb.studio.creation-recipe.v1", "template_version": VERSION,
        "workspace_id": identity, "synthetic": True,
        "config": "config.json", "entry": "WORKSPACE.org",
        "optional_accounting": {"policy": "resource-accounting.json", "command": "wb-usage",
                                "distribution": "wb-session-accounting>=1,<2", "activation": "operator invocation",
                                "workflow_distribution": "wb-session-accounting>=1.1,<2",
                                "owner_event_distribution": "wb-session-accounting>=1.2,<2",
                                "workflow_commands": ["snapshot", "inspect", "compare", "audit-delta"]},
        "optional_logical_refactoring": {
            "activation":"explicit case", "method":"wb-active-development>=0.2.9,<0.3",
            "checks":["check-unit","unit-result"], "retrieval":"wb-project-knowledge>=0.1.2,<0.2",
            "selection":"knowledge-selection.json", "verification":"wb-test-protocols>=0.1.5,<0.2",
            "discovery_owner":"workspace",
            "example_queries":[{"source":"welcome","mode":"section","query":"synthetic-purpose"},
                               {"source":"welcome","mode":"section","query":"Review a passage"}],
            "validity_mode":"shadow"},
        "disabled": ["scientific-engine", "provider", "native-session-observer", "source-editing", "linked-file-scopes", "publication-scripts"],
        "execution": "none; recipe is inert documentation",
        "files": [{"path": route, "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()} for route, content in sorted(files.items())]}
    files["recipe.json"] = json_text(recipe)
    return files


def destination_path(raw):
    # Inspect the unnormalized input: Path/resolve would erase parent traversal.
    raw = os.fspath(raw)
    if not raw or "\\" in raw or any(ord(c) < 32 for c in raw) or any(p in {"..", "."} for p in raw.split("/")):
        raise ValueError("Choose a new directory without dot/parent components or control characters")
    path = Path(raw)
    if not path.name or path == Path("/"):
        raise ValueError("Workspace must name a new directory")
    path = path.absolute()
    source = Path(__file__).absolute().parent
    if path == source or source in path.parents:
        raise ValueError("Generated workspace must be outside this template source")
    return path


def open_directory(path):
    """Open every existing absolute component without following a symlink."""
    descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_fd
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def create(raw_workspace, identity="studio-example", label="wb-studio · synthetic workspace"):
    files = payloads(identity, label)  # Validate all input before creating anything.
    destination = destination_path(raw_workspace)
    parent_fd = open_directory(destination.parent)  # Parent must already exist.
    try:
        os.mkdir(destination.name, mode=0o700, dir_fd=parent_fd)  # Existing files/dirs/links refuse.
        workspace_fd = os.open(destination.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
    finally:
        os.close(parent_fd)
    try:
        for directory in ("documents", "metadata", "publications"):
            os.mkdir(directory, mode=0o700, dir_fd=workspace_fd)
        for route, content in files.items():
            parent, _, name = route.rpartition("/")
            descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=workspace_fd) if parent else os.dup(workspace_fd)
            try:
                output = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=descriptor)
                with os.fdopen(output, "wb") as stream:
                    stream.write(content.encode("utf-8"))
            finally:
                os.close(descriptor)
    finally:
        os.close(workspace_fd)
    return {"schema": "wb.studio.creation-result.v1", "workspace": str(destination), "files_created": len(files), "template_version": VERSION, "execution": "none; application not started"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    # Keep the raw string so parent/dot path components cannot be normalized away.
    parser.add_argument("--workspace", required=True, help="NEW destination; its parent must already exist")
    parser.add_argument("--id", default="studio-example")
    parser.add_argument("--label", default="wb-studio · synthetic workspace")
    args = parser.parse_args(argv)
    try:
        result = create(args.workspace, args.id, args.label)
    except (ValueError, OSError) as error:
        parser.exit(2, "Creation refused: " + str(error) + "\n")
    print(json_text(result), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
