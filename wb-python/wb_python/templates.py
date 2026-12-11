"""Selected metadata from one existing catalog; no discovery/import/execution."""
import json
from pathlib import Path, PurePosixPath
import re

from ._files import read_regular
from .contracts import fields, text
from .errors import WorkbenchError, require

CATALOG_SCHEMA = "wb.templates.catalog.v1"
MAX_CATALOG_BYTES = 262_144
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,79}\Z")
_METADATA = ("id", "path", "entry", "kind", "python_import", "version", "status", "redistribution")


def _identifier(value):
    require(type(value) is str and _ID.fullmatch(value) is not None,
            "invalid_template", "A bounded explicit template ID is required.")
    return value


def _route(value, *, absolute):
    require(type(value) is str and 0 < len(value) <= 4096
            and not value.startswith("//") and "\\" not in value
            and all(ord(character) >= 32 and ord(character) != 127 for character in value)
            and all(part not in {".", "..", "external_references"} for part in value.split("/")),
            "unsafe_path", "Excluded and traversal routes are not accepted.")
    path = PurePosixPath(value)
    require(path.is_absolute() == absolute and str(path) == value,
            "unsafe_path", "Use a canonical selected catalog or relative metadata route.")
    return value


def _pairs(items):
    value = {}
    for key, item in items:
        require(key not in value, "invalid_catalog", "Duplicate catalog fields are not supported.")
        value[key] = item
    return value


class TemplateCatalog:
    """Deny-default catalog view; child paths are metadata and are never probed.

    The absolute catalog path and admitted IDs are trusted operator inputs.
    Catalog metadata neither installs a template nor grants rights to its source.
    """

    def __init__(self, exact_catalog, *, allowed_ids=()):
        require(isinstance(exact_catalog, (str, Path)), "invalid_catalog", "Select an exact local catalog path.")
        self._path = _route(str(exact_catalog), absolute=True)
        require(type(allowed_ids) in (list, tuple, frozenset, set) and len(allowed_ids) <= 32,
                "invalid_catalog", "Admit at most 32 explicit template IDs.")
        checked = tuple(_identifier(value) for value in allowed_ids)
        require(len(set(checked)) == len(checked), "invalid_catalog", "Admitted template IDs must be unique.")
        self._allowed = frozenset(checked)

    def _read(self):
        try:
            raw = read_regular(self._path, MAX_CATALOG_BYTES)
            value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                               parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        except (OSError, ValueError, TypeError, UnicodeError, RecursionError) as error:
            if isinstance(error, WorkbenchError):
                raise
            raise WorkbenchError("invalid_catalog", "The selected catalog is not finite UTF8 JSON.") from None
        fields(value, ("schema", "name", "version", "templates"), ("status",))
        require(value["schema"] == CATALOG_SCHEMA, "unsupported_schema", "Unsupported template catalog schema.")
        for key in ("name", "version", "status"):
            if key in value:
                text(value[key], 512)
        rows = value["templates"]
        require(type(rows) is list and len(rows) <= 128,
                "invalid_catalog", "The catalog must contain at most 128 entries.")
        selected, seen = {}, set()
        for row in rows:
            require(type(row) is dict, "invalid_catalog", "Catalog entries must be objects.")
            identity = _identifier(row.get("id"))
            require(identity not in seen, "invalid_catalog", "Catalog IDs must be unique.")
            seen.add(identity)
            if identity not in self._allowed:
                continue
            require("path" in row and "entry" in row, "invalid_catalog", "Selected template metadata needs path and entry.")
            _route(row["path"], absolute=False)
            _route(row["entry"], absolute=False)
            result = {}
            for key in _METADATA:
                if key not in row:
                    continue
                field = row[key]
                if key != "python_import" or field is not None:
                    text(field, 4096)
                result[key] = field
            selected[identity] = result
        require(self._allowed <= set(selected), "template_unavailable", "An admitted template ID is absent from this catalog.")
        return selected

    def list(self):
        if not self._allowed:
            return ()
        selected = self._read()
        return tuple(selected[identity] for identity in sorted(selected))

    def get(self, template_id):
        _identifier(template_id)
        require(template_id in self._allowed, "template_not_authorized", "Template is outside the selected catalog subset.")
        return self._read()[template_id]
