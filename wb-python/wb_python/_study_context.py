"""Bounded pinned Org sections selected by the private study operator."""

import hashlib
from pathlib import Path
import re

from ._files import no_links, read_regular
from .contracts import encoded, fields, opaque_id, text
from .errors import require


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_context(mapping, profiles):
    require(
        type(mapping) is dict and mapping.keys() <= set(profiles),
        "invalid_policy",
        "Context Profile outside the local route.",
    )
    for selectors in mapping.values():
        require(
            type(selectors) is list and len(selectors) <= 4,
            "invalid_policy",
            "At most four required Profile sections are supported.",
        )
        names = set()
        for selector in selectors:
            fields(
                selector, ("id", "path", "heading", "source_sha256", "section_sha256")
            )
            name = opaque_id(selector["id"])
            heading = text(selector["heading"], 512)
            path = Path(text(selector["path"], 1024))
            require(
                name not in names
                and not path.is_absolute()
                and ".." not in path.parts
                and path.suffix == ".org"
                and str(path) == selector["path"]
                and re.fullmatch(r"\*+ [^\r\n]+", heading)
                and all(
                    type(selector[k]) is str
                    and re.fullmatch(r"[0-9a-f]{64}", selector[k])
                    for k in ("source_sha256", "section_sha256")
                ),
                "invalid_policy",
                "Invalid pinned Profile section selector.",
            )
            names.add(name)


def select(profiles, selectors):
    if not selectors:
        return None
    sections = []
    for src in selectors:
        path = no_links(profiles.workspace / src["path"])
        # Apply the configured Session owner's named-path exclusions before any file read.
        checked = profiles._helper.local(
            profiles.workspace, src["path"], profiles._config
        )
        require(
            path == checked,
            "managed_context_changed",
            "Shared source is outside the configured workspace.",
        )
        raw = read_regular(path, 262144)
        require(
            digest(raw) == src["source_sha256"],
            "managed_context_changed",
            "Approved shared source edition changed.",
        )
        lines = raw.decode("utf-8").splitlines(keepends=True)
        headings = [
            i for i, line in enumerate(lines) if line.rstrip("\r\n") == src["heading"]
        ]
        require(
            len(headings) == 1,
            "managed_context_changed",
            "Approved Org section is absent or ambiguous.",
        )
        start = headings[0]
        # The next heading at *any* depth ends the admitted bytes. A nested
        # section with a different audience must not enter this packet.
        end = next(
            (i for i in range(start + 1, len(lines)) if re.match(r"^\*+ ", lines[i])),
            len(lines),
        )
        selected = text("".join(lines[start:end]), 8192)
        require(
            digest(selected.encode()) == src["section_sha256"],
            "managed_context_changed",
            "Approved section differs.",
        )
        sections.append({"id": src["id"], "text": selected})
    packet = encoded(
        {"schema": "wb.profile-study-context.v1", "sections": sections}
    ).decode()
    return text(packet, 12288)
