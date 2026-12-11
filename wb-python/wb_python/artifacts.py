"""Operator-registered artifacts bound to exact native Turn/item provenance."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import PurePosixPath
import re

from .contracts import RequestReference, native_id, opaque_id
from .errors import require
from ._files import no_links, read_regular


@dataclass(frozen=True)
class ArtifactRegistration:
    id: str
    thread_id: str
    turn_id: str
    native_item_id: str
    relative_path: str
    media_type: str
    bytes: int
    sha256: str

    def __post_init__(self):
        opaque_id(self.id)
        native_id(self.thread_id)
        native_id(self.turn_id)
        opaque_id(self.native_item_id)
        require(type(self.relative_path) is str, "unsafe_path", "Artifact member must be an explicit relative path.")
        p = PurePosixPath(self.relative_path)
        require(not p.is_absolute() and ".." not in p.parts
                and str(p) == self.relative_path and self.relative_path not in ("", ".")
                and not any(ord(c) < 32 for c in self.relative_path),
                "unsafe_path", "Artifact must name an explicit owned relative member.")
        require(self.media_type in ("text/plain", "text/x-python", "application/json", "image/png", "application/pdf")
                and type(self.bytes) is int and 0 <= self.bytes <= 1_048_576
                and type(self.sha256) is str and re.fullmatch(r"[0-9a-f]{64}", self.sha256),
                "invalid_artifact", "A bounded artifact descriptor with exact hash is required.")

    def descriptor(self):
        return {"id": self.id, "thread_id": self.thread_id, "turn_id": self.turn_id,
                "native_item_id": self.native_item_id, "media_type": self.media_type,
                "bytes": self.bytes, "sha256": self.sha256}


class ArtifactAccess:
    def __init__(self, owned_root, registrations=()):
        self.root = no_links(owned_root)
        require(self.root.is_dir(), "artifact_root_unavailable", "An explicit owned output scope is required.")
        self._entries = {}
        for entry in registrations:
            require(type(entry) is ArtifactRegistration and entry.id not in self._entries,
                    "invalid_artifact", "Artifact registrations must have unique IDs.")
            self._entries[entry.id] = entry

    def descriptors(self, reference, observed_item_ids):
        return [e.descriptor() for e in self._entries.values()
                if (e.thread_id, e.turn_id) == (reference.session.thread_id, reference.turn_id)
                and e.native_item_id in observed_item_ids]

    def read(self, reference, artifact_id, observed_item_ids):
        require(type(reference) is RequestReference, "invalid_contract", "An exact native request reference is required.")
        opaque_id(artifact_id)
        entry = self._entries.get(artifact_id)
        require(entry is not None and (entry.thread_id, entry.turn_id) == (reference.session.thread_id, reference.turn_id)
                and entry.native_item_id in observed_item_ids,
                "artifact_not_authorized", "Artifact is not registered to this native Turn/item.")
        raw = read_regular(self.root / entry.relative_path, 1_048_576)
        require(len(raw) == entry.bytes and hashlib.sha256(raw).hexdigest() == entry.sha256,
                "artifact_integrity_error", "Registered artifact bytes differ from their provenance descriptor.")
        return raw
