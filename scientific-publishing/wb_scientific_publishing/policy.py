"""Small operator-owned file and process boundaries, without an OS sandbox claim."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess


class PublicationError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def digest(data):
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def load_json(path):
    path = no_symlinks(path)
    return json.loads(Scope([path.parent]).read(path))


def lexical(path):
    path = Path(path).expanduser()
    if "external_references" in path.parts:
        raise PublicationError("excluded_path", "The excluded source tree is not a publication input.")
    return Path(os.path.abspath(path))


def no_symlinks(path):
    path = lexical(path)
    for candidate in [*reversed(path.parents), path]:
        try:
            if stat.S_ISLNK(candidate.lstat().st_mode):
                raise PublicationError("symlink_path", "Symlink routes are not accepted.")
        except FileNotFoundError:
            continue
    return path


class Scope:
    """Only explicit roots and references are read; there is no directory crawl."""

    def __init__(self, roots, excluded=()):
        self.roots = tuple(no_symlinks(root) for root in roots)
        if not self.roots:
            raise PublicationError("missing_scope", "At least one operator-selected source root is required.")
        self.excluded = tuple(lexical(path) for path in excluded)

    def path(self, path):
        path = lexical(path)
        if any(path == item or path.is_relative_to(item) for item in self.excluded):
            raise PublicationError("excluded_path", "The requested dependency is explicitly excluded.")
        if not any(path == root or path.is_relative_to(root) for root in self.roots):
            raise PublicationError("scope_escape", "A dependency is outside the selected source roots.")
        return no_symlinks(path)

    def read(self, path, limit=32 * 1024 * 1024):
        path = self.path(path)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError as exc:
            raise PublicationError("missing_source", f"Missing selected input: {path.name}") from exc
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                raise PublicationError("invalid_source", "Inputs must be bounded regular files.")
            data = source.read(limit + 1)
            if len(data) > limit:
                raise PublicationError("input_too_large", "The input exceeds the selected bound.")
        return data

    def output(self, path):
        path = self.output_path(path)
        if path.exists() and (not path.is_dir() or any(path.iterdir())):
            raise PublicationError("output_exists", "Use a new output directory; existing publications are preserved.")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def output_path(self, path):
        path = no_symlinks(path)
        if any(path == root or path.is_relative_to(root) or root.is_relative_to(path) for root in self.roots):
            raise PublicationError("output_overlap", "Generated outputs need a root separate from source roots.")
        return path

    def identify(self, path):
        path = self.path(path)
        for index, root in enumerate(self.roots):
            if path == root or path.is_relative_to(root):
                return f"root{index}/{path.relative_to(root).as_posix()}"
        raise AssertionError("scope identity")


def command(argv, *, cwd=None, input_text=None, timeout=180):
    """Fixed caller-constructed argv only. No shell or caller credentials."""
    argv = [str(x) for x in argv]
    if "/" in argv[0] and not Path(argv[0]).is_absolute():
        argv[0] = str(Path(argv[0]).absolute())
    env = {name: value for name, value in os.environ.items()
           if name in ("PATH", "LANG", "LC_ALL", "TZ", "SYSTEMROOT")}
    if cwd:
        scratch = Path(cwd) / ".cache"
        scratch.mkdir(exist_ok=True)
        env.update(XDG_CACHE_HOME=str(scratch), TMPDIR=str(scratch),
                   QUARTO_LOG_LEVEL="WARNING", PYTHONDONTWRITEBYTECODE="1")
    try:
        result = subprocess.run([str(x) for x in argv], cwd=cwd, input=input_text,
                                capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as exc:
        raise PublicationError("dependency_unavailable", "The selected document tool is unavailable.") from exc
    except subprocess.TimeoutExpired as exc:
        raise PublicationError("tool_timeout", "The bounded document operation timed out.") from exc
    if result.returncode:
        raise PublicationError("tool_failed", f"Document tool failed: {result.stderr[-3000:]}")
    return result
