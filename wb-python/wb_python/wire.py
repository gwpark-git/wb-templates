"""Public closed stdio wire contract; contains no Sandbox runtime dependencies."""
from __future__ import annotations

import json
import math
import re

from .contracts import encoded, fields
from .errors import WorkbenchError, require

REMOTE_SCHEMA = "wb.python.remote.v1"
MAX_WIRE_REQUEST = 65_536
MAX_WIRE_RESPONSE = 2_097_152
OPERATIONS = frozenset({"profile.list", "profile.inspect", "session.list", "session.attach",
                        "session.resume", "request.submit", "request.start", "request.status",
                        "request.events", "request.result", "request.artifact"})
CORRELATION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


def correlation_id(value):
    require(type(value) is str and CORRELATION.fullmatch(value) is not None,
            "invalid_identifier", "A bounded wire correlation ID is required.")
    return value


def _object(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "invalid_contract", "Duplicate JSON object fields are not supported.")
        value[key] = item
    return value


def decode_request(raw, *, extensions=None):
    require(type(raw) is bytes and len(raw) <= MAX_WIRE_REQUEST,
            "request_too_large", "Remote request exceeds the byte bound.")
    try:
        def finite_number(text):
            value = float(text)
            if not math.isfinite(value):
                raise ValueError("Nonfinite JSON number")
            return value
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                           parse_float=finite_number,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise WorkbenchError("invalid_json", "A finite bounded UTF8 JSON request is required.") from None
    fields(value, ("schema", "id", "operation", "arguments"))
    correlation_id(value["id"])
    try:
        operations = OPERATIONS if value["schema"] == REMOTE_SCHEMA else (extensions or {}).get(value["schema"]) if type(value["schema"]) is str else None
        require(operations is not None, "unsupported_schema", "Unsupported remote protocol version.")
        require(type(value["operation"]) is str and value["operation"] in operations,
                "unsupported_operation", "Only the documented closed endpoint operations are supported; Session creation requires the existing operator bootstrap and explicit scope registration.")
        require(type(value["arguments"]) is dict, "invalid_contract", "Operation arguments must be an object.")
    except WorkbenchError as error:
        error.wire_id = value["id"]
        raise
    return value


def encode_response(value):
    raw = encoded(value)
    require(len(raw) <= MAX_WIRE_RESPONSE, "result_too_large", "Remote response exceeds the byte bound.")
    return raw


def response(identity, *, result=None, error=None, schema=REMOTE_SCHEMA):
    return {"schema": schema, "id": identity,
            **({"error": error} if error is not None else {"result": result})}
