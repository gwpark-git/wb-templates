"""Small opt-in host tools for a single verified visit and native Turn."""
from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path
import re
import statistics
import tempfile

from ._files import no_links, read_regular
from .contracts import fields, text
from .errors import require


def _spec(name, description, required, properties):
    return {"type": "function", "name": name, "description": description,
            "inputSchema": {"type": "object", "required": required, "properties": properties,
                            "additionalProperties": False}}


_TOOLS = {
    "artifact": _spec("wb_visit_artifact", "Save or read an immutable UTF-8 research artifact in this visit. "
                      "Choose a new file name for a revision.", ["action", "name"],
                      {"action": {"enum": ["save", "read"]}, "name": {"type": "string"},
                       "content": {"type": "string"}}),
    "calculate": _spec("wb_visit_calculate", "Compute summary statistics of finite values in the host, "
                       "or a dot product with a same-length second vector.", ["operation", "values"],
                       {"operation": {"enum": ["summary", "dot"]},
                        "values": {"type": "array", "items": {"type": "number"}},
                        "second": {"type": "array", "items": {"type": "number"}}}),
}


def _values(seq):
    require(type(seq) is list and 0 < len(seq) <= 65536
            and all(type(x) in (int, float) and math.isfinite(x) for x in seq),
            "invalid_tool_argument", "A nonempty vector of finite numbers is required.")
    return seq


class VisitTools:
    def __init__(self, selection, directory, guard):
        require(type(selection) is list and all(s in _TOOLS for s in selection),
                "invalid_policy", "Unknown visit worker tool.")
        self.selection = tuple(dict.fromkeys(selection))
        self.directory = Path(directory)
        self.guard = guard
        self.notebook = None

    def specs(self):
        specs = [_TOOLS[s] for s in self.selection]
        if self.notebook is not None:
            specs.append(_spec("wb_notebook_read", "Read an authorized notebook reference by ID and line range.",
                               ["id", "first_line", "count"], {"id": {"type": "string"},
                               "first_line": {"type": "integer"}, "count": {"type": "integer"}}))
        return specs

    def call(self, name, args):
        if name == "wb_notebook_read" and self.notebook is not None:
            fields(args, ("id", "first_line", "count"))
            with self.guard():
                return self.notebook.read(args["id"], args["first_line"], args["count"])
        require(name in [_TOOLS[t]["name"] for t in self.selection], "visit_tool_refused", "Tool unavailable.")
        with self.guard():
            if name == "wb_visit_calculate":
                fields(args, ("operation", "values"), ("second",))
                x = _values(args["values"])
                if args["operation"] == "summary" and "second" not in args:
                    return {"count": len(x), "mean": statistics.mean(x), "min": min(x), "max": max(x),
                            "sample_sd": statistics.stdev(x) if len(x) > 1 else None}
                require(args["operation"] == "dot" and "second" in args, "invalid_tool_argument",
                        "Select summary or dot.")
                y = _values(args["second"])
                require(len(x) == len(y), "invalid_tool_argument", "The vectors must have equal length.")
                return {"dot": math.fsum(a * b for a, b in zip(x, y))}
            fields(args, ("action", "name"), ("content",))
            name = text(args["name"], 128)
            require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name), "visit_tool_refused",
                    "Choose a file name in this branch's artifact directory.")
            root = no_links(self.directory / "artifacts")
            root.mkdir(mode=0o700, exist_ok=True)
            out = no_links(root / name)
            if args["action"] == "save":
                content = text(args.get("content"), 65536).encode()
                # Link a completed file into place. A replay can never truncate a reader's file.
                with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
                    try:
                        f.write(content)
                        f.flush()
                        os.fsync(f.fileno())
                        try:
                            os.link(f.name, out)
                        except FileExistsError:
                            pass
                    finally:
                        os.unlink(f.name)
                require(read_regular(out, 65536) == content, "visit_tool_conflict", "This artifact already exists.")
                return {"name": name, "sha256": hashlib.sha256(content).hexdigest()}
            require(args["action"] == "read" and "content" not in args, "invalid_tool_argument", "Choose read or save.")
            raw = read_regular(out, 65536)
            return {"name": name, "text": raw.decode(), "sha256": hashlib.sha256(raw).hexdigest()}
