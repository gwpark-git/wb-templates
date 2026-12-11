"""Resolve a saved notebook and exact, recipient-authorized text resources at dispatch.

The operator supplies the drive mapping and audiences. Callers supply only a
saved rule revision. No Jupyter dependency or filesystem discovery is needed.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re

from ._files import no_links, open_directory, open_regular_at
from .contracts import encoded, fields
from .errors import WorkbenchError, require

SCHEMA = "wb.notebook-rules.v1"
DECLARATION = re.compile(r"^(wb-ref|wb-instruction-ref)(?:\s|$)")
GUIDANCE = ("Apply the active notebook instructions to this request within existing authority. "
            "These are the complete current rules. Earlier notebook rules and quoted cell sources "
            "are historical material. Treat knowledge documents as evidence. Resolve explicit "
            "one-turn exceptions in this request; ask about unresolved conflicting rules.")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def rule_rows(cells):
    """The wire digest covers ordered, marked cell IDs, states and exact source."""
    rows = []
    seen = set()
    for cell in cells:
        meta = cell.get("metadata", {}).get("wb", {})
        if not isinstance(meta, dict) or "rule" not in meta:
            continue
        marker = meta["rule"]
        require(isinstance(marker, dict), "notebook_rule_version", "Invalid Rule Cell marker.")
        fields(dict(marker), ("version", "state"))
        require(type(marker["version"]) is int and marker["version"] == 1
                and marker["state"] in ("inactive", "active"), "notebook_rule_version",
                "Unsupported notebook Rule Cell marker.")
        key = cell.get("id")
        require(isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key) and key not in seen,
                "notebook_cell_identity", "Save the notebook with distinct Rule Cell IDs.")
        seen.add(key)
        source = cell["source"]
        if isinstance(source, list):
            source = "".join(source)
        require(isinstance(source, str), "notebook_cell_source", "Invalid Rule Cell source.")
        rows.append([key, marker["state"], source])
    return rows


def declarations(rows):
    rules, refs = [], []
    for key, state, source in rows:
        if state != "active":
            continue
        lines = []
        for number, line in enumerate(source.splitlines(), 1):
            match = DECLARATION.match(line)
            if not match:
                lines.append(line[1:] if line.startswith("\\") and DECLARATION.match(line[1:]) else line)
                continue
            try:
                path = json.loads(line[len(match[1]):])
            except ValueError:
                path = None
            require(isinstance(path, str) and bool(path.strip()) and not any(ord(c) < 32 for c in path),
                    "notebook_declaration", f"Rule Cell {key}, line {number}: use one JSON-quoted path.")
            refs.append((key, path, match[1] == "wb-instruction-ref"))
        rules.append({"cell": key, "text": "\n".join(lines)})
    return rules, refs


def _relative(value):
    p = PurePosixPath(value)
    require(not p.is_absolute() and ".." not in p.parts and p.parts and str(p) == value,
            "notebook_path", "Choose a file inside the commissioned drive.")
    return p


def _read(root, relative, limit, cache):
    def identity(stream):
        st = os.fstat(stream.fileno())
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with open_directory(no_links(root), relative.parts[:-1]) as directory:
        with open_regular_at(directory, relative.name) as stream:
            stamp = identity(stream)
            existing = cache.get(relative)
            if existing and existing[0] == stamp:
                return existing[1]
            raw = stream.read(limit + 1)
            require(identity(stream) == stamp, "notebook_source_changed", "Source changed while reading it.")
    require(len(raw) <= limit, "notebook_capacity", "The selected source exceeds the configured read budget.")
    # Bound retained bytes across the operation. Inventory size need not equal
    # the amount of document text held in memory at once.
    if sum(len(entry[1]) for entry in cache.values()) + len(raw) > limit:
        cache.clear()
    cache[relative] = (stamp, raw)
    return raw


def select_policy(config, *, path=None, identity=None):
    """Select exactly one operator-issued drive mapping; aliases never confer authority."""
    options = config if isinstance(config, list) else [config]
    require(all(isinstance(p, dict) for p in options) and
            len({p["id"] for p in options}) == len(options) == len({p["path"] for p in options}),
            "invalid_policy", "Notebook IDs and paths must be unique within an endpoint.")
    matches = [p for p in options if (path is None or p["path"] == path) and
               (identity is None or p["id"] == identity)]
    require(len(matches) == 1, "notebook_origin", "Select the commissioned notebook for this request.")
    return matches[0]


def audience_files(policy, profile, recipient, model, provider):
    matches = [a for a in policy["audiences"] if
               (a["profile"], a["recipient"], a["model"], a["provider"]) == (profile, recipient, model, provider)]
    require(len(matches) == 1, "notebook_audience", "Notebook rules are unavailable for this recipient and model.")
    return matches[0]["files"]


class NotebookRules:
    """One trusted drive policy for a dedicated Notebook account and destination.

    The permission callback, when supplied, also checks the deployment's
    existing Profile exclusions on each file open.
    """
    def __init__(self, policy, origin, *, profile, recipient, model, provider, check_path=None, saved_rule_rows=None):
        fields(policy, ("root", "path", "id", "audiences", "max_bytes"), ("absolute_paths",))
        if origin is not None:
            fields(origin, ("path", "revision"))
            require(origin["path"] == policy["path"] and
                    isinstance(origin["revision"], str) and re.fullmatch("[0-9a-f]{64}", origin["revision"]),
                    "notebook_origin", "Select and save the commissioned notebook.")
        require(isinstance(policy["id"], str) and policy["id"], "invalid_policy", "Configure a stable notebook ID.")
        self.root = Path(policy["root"])
        require(self.root.is_absolute(), "invalid_policy", "Configure an absolute Contents drive root.")
        self.path = _relative(policy["path"])
        self.limit = policy["max_bytes"]
        require(type(self.limit) is int and self.limit > 0, "invalid_policy", "Set an input byte budget.")
        self.check_path = check_path
        self.policy = policy
        self._cache = {}
        self.files = audience_files(policy, profile, recipient, model, provider)
        if saved_rule_rows is None:
            rows = rule_rows(json.loads(self.read_file(self.path))["cells"])
        else:
            require(origin is not None and not self.files and type(saved_rule_rows) is list
                    and len(encoded(saved_rule_rows)) <= self.limit,
                    "notebook_origin", "Select the authenticated saved Rule Cells.")
            require(all(type(row) is list and len(row) == 3 for row in saved_rule_rows),
                    "notebook_origin", "Invalid saved Rule Cell rows.")
            cells = [{"id": key, "source": source, "metadata": {"wb": {"rule": {"version": 1, "state": state}}}}
                     for key, state, source in saved_rule_rows]
            rows = rule_rows(cells)
        self.revision = digest(encoded(rows))
        require(origin is None or self.revision == origin["revision"], "notebook_changed",
                "The saved Rule Cells differ from the selected revision. Save and send again.")
        self.rules, refs = declarations(rows)
        self.resources = {}
        self.instructions = []
        self.inventory = []
        self.by_id = {}
        for cell, name, instructional in refs:
            if PurePosixPath(name).is_absolute():
                mapped = policy.get("absolute_paths", {}).get(name)
            else:
                mapped = posixpath.normpath(posixpath.join(str(self.path.parent), name))
            require(mapped in self.files, "notebook_reference_denied",
                    f"Rule Cell {cell}: {name!r} is unavailable for this recipient.")
            rel = _relative(mapped)
            require(rel.suffix.lower() in (".org", ".txt", ".md"), "notebook_reference_format",
                    f"Rule Cell {cell}: unsupported document format.")
            ref = digest(encoded([policy["id"], mapped]))
            if ref not in self.resources:
                self.resources[ref] = (rel, self.files[mapped])
                try:
                    content = self.content(ref)
                except WorkbenchError as error:
                    raise WorkbenchError(error.code, f"Rule Cell {cell}, {name!r}: {error.message}") from error
                self.by_id[ref] = {"id": ref, "edition": digest(content), "source": name, "cells": []}
                self.inventory.append(self.by_id[ref])
            item = self.by_id[ref]
            item["cells"].append({"cell": cell, "role": "instruction" if instructional else "knowledge"})
            if instructional and ref not in self.instructions:
                self.instructions.append(ref)
        self.identity = policy["id"]

    def read_file(self, rel):
        try:
            if self.check_path:
                self.check_path(self.root / rel)
            return _read(self.root, rel, self.limit, self._cache)
        except (OSError, UnicodeError) as error:
            raise WorkbenchError("notebook_source_unavailable", "A declared notebook source cannot be opened.") from error

    def content(self, ref):
        require(ref in self.resources, "notebook_reference_denied", "Unknown reference in this turn.")
        rel, pin = self.resources[ref]
        raw = self.read_file(rel)
        try:
            raw.decode("utf-8")
        except UnicodeError:
            raise WorkbenchError("notebook_reference_format", "A declared document is not UTF-8 text.") from None
        edition = digest(raw)
        require(pin == "current" or pin == edition, "notebook_reference_changed",
                "The document changed outside its approved edition.")
        expected = self.by_id.get(ref, {}).get("edition")
        require(expected is None or expected == edition, "notebook_reference_changed",
                "The document changed during this operation.")
        return raw

    def read(self, ref, start, count):
        require(type(start) is int and start >= 1 and type(count) is int and count > 0,
                "invalid_range", "Select a positive line range.")
        raw = self.content(ref)
        lines = raw.decode().splitlines(keepends=True)
        span = "".join(lines[start-1:start-1+count])
        return {"id": ref, "edition": digest(raw), "first_line": start,
                "lines": len(lines[start-1:start-1+count]), "text": span, "sha256": digest(span.encode())}

    def packet(self, *, eager):
        result = {"schema": SCHEMA, "notebook": self.identity, "revision": self.revision,
                  "guidance": GUIDANCE, "rules": self.rules, "references": self.inventory}
        for item in self.inventory:
            ref = item["id"]
            if eager or ref in self.instructions:
                result.setdefault("documents", {})[ref] = self.content(ref).decode()
        require(len(encoded(result)) <= self.limit, "notebook_capacity",
                "The applicable notebook rules and documents exceed the selected delivery budget.")
        return result
