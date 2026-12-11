"""Bounded discovery on selected workbench roots, with no execution or indexing."""

from collections import deque
from fnmatch import fnmatchcase
from hashlib import sha256
from heapq import nsmallest
import os
from pathlib import PurePosixPath
import re
import stat
from time import monotonic
from uuid import uuid4

from ._files import no_links, open_directory, read_at
from .api_runtime import safe_text
from .api_workbench import MAX_DOCUMENT, stable_path
from .errors import WorkbenchError, require


DOCUMENTS = (".org", ".md", ".txt", ".rst")
SOURCE = DOCUMENTS + (".py", ".sh", ".json", ".toml", ".yaml", ".yml", ".cpp", ".h", ".hpp", ".c", ".cc",
                      ".f90", ".r", ".m", ".js", ".ts", ".jsx", ".tsx", ".css", ".html", ".qmd", ".tex", ".ipynb")
SOURCE_NAMES = {"Makefile", "Dockerfile", "LICENSE", "NOTICE"}
IGNORED = {"scratch", "tmp", "temp", "proposals", "backups", "backup_package", "archives", "plugins.backup",
           "build", "node_modules", "__pycache__", "quarantine", "quarantined", "first-stage-quarantine", "second-stage-quarantine",
           "credentials", "secrets", "private", "skills_common"}
SENSITIVE_NAME = re.compile(r"(?:auth|credentials?|secrets?|tokens?|id_rsa|id_ed25519)(?:[._-]|$)", re.IGNORECASE)
DISCOVERY_PAGE = 24
SEARCH_PAGE_ENTRIES = 6000
ORG_HEADING = re.compile(r"^(\*+) (.+?)[ \t]*\r?\n?$")


def root_path(value):
    return PurePosixPath(".") if value == "." else stable_path(value)


def line_span(value):
    if not value:
        return None
    match = re.fullmatch(r"([1-9][0-9]{0,11}):([1-9][0-9]{0,11}|\*)(?:@([0-9]{1,12}))?", value, re.ASCII)
    require(match is not None, "line_range", "Use inclusive line numbers, for example 20:100.")
    start, end, column = match.groups()
    start, end = int(start), None if end == "*" else int(end)
    require(end is None or start <= end, "line_range", "The last line must be at or after the first line.")
    return [start, end, int(column)] if column is not None else [start, end]


def text_prefix(text, byte_room):
    raw = text.encode()
    if len(raw) <= byte_room:
        return text, ""
    head = raw[:byte_room].decode("utf-8", errors="ignore")
    return head, text[len(head):]


class WorkspaceDiscovery:
    def __init__(self, workbench, roots, protected, suffixes):
        self.wb, self.roots, self.suffixes = workbench, roots, suffixes
        self.protected = {tuple(part.casefold() for part in path.parts) for path in protected}
        info = self.wb.workspace.stat()
        self.identity = (info.st_dev, info.st_ino)
        self.source_pins = {}
        self.search = None

    def allows(self, path):
        if (not any(path.is_relative_to(root) for root in self.roots)
                or self.blocks_protected(path)
                or any(part.startswith(".") or part.casefold() in IGNORED or SENSITIVE_NAME.match(part)
                       for part in path.parts)):
            return False
        try:
            self.wb.check_path(path, disclosure=True)
        except WorkbenchError:
            return False
        return True

    def blocks_protected(self, path):
        parts = tuple(part.casefold() for part in path.parts)
        return any(parts[:len(prefix)] == prefix for prefix in self.protected)

    def resolve(self, path):
        require(self.allows(path), "not_admitted", "Select a resource within the approved roots.")
        return no_links(self.wb.workspace / path)

    def directory(self, path):
        require(self.allows(path), "not_admitted", "Select a directory within the approved roots.")
        return open_directory(self.wb.workspace, path.parts, identity=self.identity)

    @staticmethod
    def supports(path, suffixes):
        return path.suffix.casefold() in suffixes or (suffixes == SOURCE and path.name in SOURCE_NAMES)

    def read_bytes(self, value, maximum=None):
        path = stable_path(value)
        require(self.allows(path), "not_admitted", "Select a resource within the approved roots.")
        require(self.supports(path, self.suffixes), "document_type", "Select a supported text or source file.")
        with self.directory(path.parent) as descriptor:
            return read_at(descriptor, path.name, maximum)

    def source_page(self, value, *, heading=None, span=None, seconds=12, pin_only=False, match_text=None):
        """Hash and check the entire edition while retaining at most one text page."""
        path = stable_path(value)
        require(self.allows(path), "not_admitted", "Select a resource within the approved roots.")
        require(self.supports(path, self.suffixes), "document_type", "Select a supported text or source file.")
        deadline = monotonic() + seconds
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with self.directory(path.parent) as parent, os.fdopen(os.open(path.name, flags, dir_fd=parent), "rb") as source:
            info = os.fstat(source.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe_path", "A regular single-link file is required.")
            identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            cached = self.source_pins.get(path)
            if pin_only and match_text is None and cached and cached[0] == identity:
                return {"sha256": cached[1]}
            digest = sha256()
            number = size = matches = level = 0
            page = []
            first_line = last_line = next_line = None
            next_column = 0
            match_line = None
            first, last = span[:2] if span else (1, None)
            column = span[2] if span and len(span) > 2 else 0
            for raw in source:
                require(monotonic() < deadline, "source_scan_timeout", "The source scan exceeded the tool's time window.")
                number += 1
                digest.update(raw)
                text = raw.decode("utf-8")
                if text.strip():
                    safe_text(text, None)
                if pin_only:
                    if match_text is not None and match_line is None and match_text in text.casefold():
                        match_line = number
                    continue
                if heading is not None and (match := ORG_HEADING.fullmatch(text)):
                    depth = len(match[1])
                    if level and depth <= level:
                        level = 0
                    if match[2] == heading:
                        matches += 1
                        level = depth
                if ((heading is not None and not level) or number < first
                        or (last is not None and number > last) or next_line is not None):
                    continue
                start = column if number == first else 0
                require(start <= len(text), "line_range", "The source line is shorter than the selected cursor.")
                prefix, more = text_prefix(text[start:], MAX_DOCUMENT - size)
                if more and page:
                    next_line = number
                    continue
                if more:
                    next_line, next_column = number, start + len(prefix)
                first_line = first_line if first_line is not None else number
                last_line = number
                size += len(prefix.encode())
                page.append(prefix)
            final = os.fstat(source.fileno())
            require(identity == (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns, final.st_ctime_ns),
                    "source_changed", "The source changed during its scan. Read the current edition again.")
        pin = digest.hexdigest()
        self.source_pins[path] = (identity, pin)
        if pin_only:
            return {"sha256": pin, "match_line": match_line}
        require(heading is None or matches == 1, "heading_missing_or_ambiguous", "Select one exact, unique Org heading.")
        require(first <= number or not span, "line_range", "The starting line is outside the document.")
        result = {"sha256": pin, "text": "".join(page)}
        if next_line is not None:
            cursor = f"{next_line}:{last if last is not None else '*'}"
            if next_column:
                cursor += f"@{next_column}"
            result.update(page_lines=[first_line, last_line], next_line=next_line, next_lines=cursor)
        return result

    def is_regular(self, path):
        try:
            with self.directory(path.parent) as descriptor:
                info = os.stat(path.name, dir_fd=descriptor, follow_symlinks=False)
            return stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        except (OSError, WorkbenchError):
            return False

    def _entry(self, parent, entry, suffixes):
        path = parent / entry.name
        if any(ord(char) < 32 for char in entry.name) or not self.allows(path):
            return None
        try:
            info = entry.stat(follow_symlinks=False)
        except FileNotFoundError:
            return None
        if stat.S_ISDIR(info.st_mode):
            return path, "directory"
        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and self.supports(path, suffixes):
            return path, "file"
        return None

    def _walk(self, bases, suffixes):
        queue = deque(bases)
        seen = set(bases)
        while queue:
            parent = queue.popleft()
            try:
                with self.directory(parent) as descriptor, os.scandir(descriptor) as scan:
                    for entry in scan:
                        child = self._entry(parent, entry, suffixes)
                        if child and child[1] == "directory" and child[0] not in seen:
                            seen.add(child[0])
                            queue.append(child[0])
                        yield child
            except (FileNotFoundError, NotADirectoryError, PermissionError):
                yield None

    def discover(self, directory, mode, query, seconds):
        require(mode in {"list", "path", "glob", "text", "next"}, "invalid_discovery_mode",
                "Use list, path, glob, text, or next discovery.")
        deadline = monotonic() + seconds
        base = root_path(directory or ".")
        bases = self.roots if base == PurePosixPath(".") and base not in self.roots else [base]
        if mode == "list":
            if bases != [base]:
                return {"entries": [{"path": str(root), "kind": "directory"} for root in bases], "truncated": False}
            ended = False

            def children(scan):
                nonlocal ended
                for entry in scan:
                    if monotonic() >= deadline:
                        ended = True
                        break
                    child = self._entry(base, entry, SOURCE)
                    if child and str(child[0]) > query:
                        yield str(child[0]), child[1]

            with self.directory(base) as descriptor, os.scandir(descriptor) as scan:
                ordered = nsmallest(DISCOVERY_PAGE + 1, children(scan))
            page = [{"path": name, "kind": kind} for name, kind in ordered[:DISCOVERY_PAGE]]
            result = {"entries": page, "truncated": ended or len(ordered) > DISCOVERY_PAGE}
            if ended:
                result["action"] = "Use a paged path or glob search for this directory."
            elif len(ordered) > DISCOVERY_PAGE:
                result["next_after"] = page[-1]["path"]
            return result
        if mode == "next":
            require(not directory and self.search and query == self.search[0], "invalid_search_cursor",
                    "Continue the current recursive search with its cursor and an empty directory.")
        else:
            needle = safe_text(query, None).casefold()
            require(all(self.allows(path) for path in bases), "not_admitted", "Select an authorized search directory.")
            if self.search:
                self.search[3].close()
            self.search = (uuid4().hex, mode, needle, self._walk(bases, self.suffixes if mode == "text" else SOURCE))
        cursor, mode, needle, walk = self.search
        entries = []
        skipped = 0
        truncated = True
        for _ in range(SEARCH_PAGE_ENTRIES):
            if len(entries) >= DISCOVERY_PAGE or monotonic() >= deadline:
                break
            try:
                child = next(walk)
            except StopIteration:
                self.search = None
                truncated = False
                break
            if child is None:
                continue
            path, kind = child
            name = str(path)
            if mode == "path" and needle not in name.casefold() or mode == "glob" and not fnmatchcase(name.casefold(), needle):
                continue
            result = {"path": name, "kind": kind}
            if mode == "text":
                if kind != "file":
                    continue
                try:
                    found = self.source_page(name, seconds=deadline - monotonic(), pin_only=True, match_text=needle)
                except (WorkbenchError, UnicodeError, OSError):
                    skipped += 1
                    continue
                if found["match_line"] is None:
                    continue
                result["line"] = found["match_line"]
            entries.append(result)
        result = {"entries": entries, "truncated": truncated}
        if truncated:
            result["cursor"] = cursor
        if skipped:
            result["unreadable_files"] = skipped
        return result

    def file(self, value):
        path = stable_path(value)
        target = self.resolve(path)
        require(self.supports(path, self.suffixes), "document_type", "Select a supported text or source file.")
        return target
