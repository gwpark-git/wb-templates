"""Append-only native-ID correlation evidence, never execution or state authority."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .contracts import RequestReference, encoded
from .errors import WorkbenchError, require
from ._files import no_links, read_regular


class ReceiptLog:
    def __init__(self, directory):
        self.directory = no_links(directory)
        require(self.directory.is_dir(), "receipt_root_unavailable",
                "Select an existing private owned receipt directory.")
        info = self.directory.stat()
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                "unsafe_receipt_root", "Receipt directory must be private and owned by this user.")

    @staticmethod
    def reference_id(reference):
        require(type(reference) is RequestReference, "invalid_contract", "A native request reference is required.")
        raw = encoded(reference.as_dict()) + b"\n"
        return hashlib.sha256(raw).hexdigest()

    def record(self, reference):
        identity = self.reference_id(reference)
        raw = encoded(reference.as_dict()) + b"\n"
        path = self.directory / (identity + ".json")
        try:
            with path.open("xb") as stream:
                os.chmod(path, 0o600)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            descriptor = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        except FileExistsError:
            require(read_regular(path, 65_536) == raw, "receipt_integrity_error", "Existing native reference evidence differs.")
        except OSError:
            error = WorkbenchError("receipt_write_failed", "Native acknowledgement exists but saving its reference failed; preserve the returned IDs.")
            error.reference = reference.as_dict()
            raise error from None
        return identity

    def read(self, identity):
        require(type(identity) is str and len(identity) == 64 and all(c in "0123456789abcdef" for c in identity),
                "invalid_identifier", "A receipt content hash is required.")
        raw = read_regular(self.directory / (identity + ".json"), 65_536)
        require(hashlib.sha256(raw).hexdigest() == identity, "receipt_integrity_error", "Native reference evidence changed.")
        try:
            return RequestReference.from_dict(json.loads(raw))
        except (ValueError, TypeError, KeyError):
            raise WorkbenchError("receipt_integrity_error", "Invalid native reference evidence.") from None
