"""Pure selected-context construction and cross-authority reference resolution."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import PurePosixPath
import re
import uuid

from .errors import WorkbenchError, require

WIRE_VERSION = "wb.python.v1"
MAX_REQUEST_BYTES = 65_536
MAX_RESULT_BYTES = 1_048_576
PROFILE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,79}\Z")
OPAQUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}\Z")


def encoded(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        raise WorkbenchError("invalid_contract", "Finite bounded JSON is required.") from None


def fields(value, required, optional=()):
    require(type(value) is dict and set(required) <= set(value)
            and not set(value) - set(required) - set(optional),
            "invalid_contract", "Fields do not match the closed operation contract.")


def text(value, limit=32_768, *, empty=False):
    require(type(value) is str, "invalid_text", "Explicit UTF8 text is required.")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        raise WorkbenchError("invalid_text", "Explicit UTF8 text is required.") from None
    require(size <= limit and (empty or bool(value.strip())) and "\x00" not in value,
            "invalid_text", "Text must be nonblank and within the byte bound.")
    return value


def native_id(value):
    require(type(value) is str, "invalid_identifier", "A native UUID identity is required.")
    try:
        valid = str(uuid.UUID(value)) == value
    except ValueError:
        valid = False
    require(valid, "invalid_identifier", "A canonical native UUID identity is required.")
    return value


def opaque_id(value):
    require(type(value) is str and OPAQUE.fullmatch(value) is not None,
            "invalid_identifier", "A bounded opaque native identity is required.")
    return value


def profile_name(value):
    require(type(value) is str and PROFILE.fullmatch(value) is not None,
            "invalid_profile", "An explicit existing Profile name is required.")
    return value


def canonical_cwd(value):
    require(type(value) is str and "\x00" not in value and "\n" not in value,
            "invalid_workspace", "An explicit absolute workspace is required.")
    p = PurePosixPath(value)
    require(p.is_absolute() and ".." not in p.parts and str(p) == value,
            "invalid_workspace", "Workspace must be a canonical absolute path.")
    return value


@dataclass(frozen=True)
class SessionReference:
    profile: str
    thread_id: str
    session_id: str
    cwd: str
    main_activation: int | None = None

    def __post_init__(self):
        profile_name(self.profile)
        native_id(self.thread_id)
        native_id(self.session_id)
        canonical_cwd(self.cwd)
        require(self.main_activation is None or (type(self.main_activation) is int and self.main_activation > 0),
                "invalid_contract", "Main activation must be a positive integer when supplied.")

    def require_activation(self, observed):
        """Only an unversioned route can accept an unversioned selection."""
        require((observed is None or type(observed) is int) and observed == self.main_activation,
                "main_changed", "Check prior acceptance. Reattach using Client 0.4.2 with scoped_sessions=True "
                "before sending new work to a designated Main.")

    def as_dict(self):
        # Older unversioned receipts keep their exact canonical representation.
        data = asdict(self)
        if self.main_activation is None:
            del data["main_activation"]
        return data


def main_origin(native):
    """A positive conflicting native field defeats a Main claim on every supported transport."""
    require(native.get("parentThreadId") is None and native.get("forkedFromId") is None
            and native.get("threadSource", "user") == "user"
            and native.get("ephemeral", False) is False and native.get("archived", False) is False,
            "main_changed", "Check the designated native Main. A fork or temporary worker cannot stand in for it.")


def resolve_session_reference(profile, thread_id, workspace, binding, recovery, native):
    """Join authoritative metadata without reading files, binding or launching work.

    Inputs must come from the configured trusted helper/native adapters. This pure
    function validates consistency; dictionaries supplied by an attacker are not
    authenticated authority merely because they pass structural validation.
    """
    profile_name(profile)
    native_id(thread_id)
    canonical_cwd(workspace)
    require(type(binding) is dict and binding.get("profile") == profile
            and type(binding.get("confirmation")) is str and bool(binding["confirmation"].strip()),
            "profile_unconfirmed", "The selected native Thread needs its existing confirmed Profile binding.")
    require(type(recovery) is dict and recovery.get("state") == "READY"
            and recovery.get("profile") == profile and recovery.get("thread_id") == thread_id,
            "recovery_mismatch", "Authoritative selected Profile recovery is unavailable or mismatched.")
    require(type(native) is dict and native.get("id") == thread_id,
            "thread_mismatch", "Native Thread identity differs from the explicitly selected Thread.")
    require(native.get("cwd") == workspace, "workspace_mismatch",
            "Native Thread belongs to a different workspace.")
    if "main_activation" in recovery:
        require(recovery["main_activation"] is not None, "invalid_contract", "Main activation is missing.")
        main_origin(native)
    return SessionReference(profile, thread_id, native_id(native.get("sessionId")), workspace,
                            recovery.get("main_activation"))


@dataclass(frozen=True)
class RequestSpec:
    """Validated request, not an accepted native submission or execution approval."""
    message: str
    context: tuple = ()

    def __post_init__(self):
        require(type(self.context) is tuple, "invalid_context", "Use an immutable tuple of explicitly supplied context text.")
        value = {"message": self.message, "context": list(self.context)}
        _validate_request(value)

    def as_dict(self):
        return {"schema": WIRE_VERSION, "message": self.message, "context": list(self.context)}

    def native_input(self):
        # Context is supplied text, never a filename, object lookup or environment read.
        result = [{"type": "text", "text": self.message, "text_elements": []}]
        for selected in self.context:
            result.append({"type": "text", "text": "Explicitly selected context:\n" + selected,
                           "text_elements": []})
        return result

    @property
    def sha256(self):
        return hashlib.sha256(encoded(self.as_dict())).hexdigest()


def _validate_request(value):
    fields(value, ("message",), ("schema", "context"))
    require(value.get("schema", WIRE_VERSION) == WIRE_VERSION,
            "unsupported_schema", "Unsupported wb-python wire contract.")
    text(value["message"])
    context = value.get("context", [])
    require(type(context) is list and len(context) <= 8,
            "invalid_context", "Context must be at most eight explicitly supplied text fragments.")
    for selected in context:
        text(selected, 16_384)
    require(len(encoded(value)) <= MAX_REQUEST_BYTES, "request_too_large",
            "Selected request/context exceeds the request byte bound.")


def build_request(value):
    _validate_request(value)
    return RequestSpec(value["message"], tuple(value.get("context", [])))


@dataclass(frozen=True)
class RequestReference:
    """Native IDs plus correlation evidence; never a second request-state store."""
    session: SessionReference
    queue_id: str
    client_message_id: str
    request_sha256: str
    turn_id: str | None = None
    correlation_item_id: str | None = None

    def __post_init__(self):
        require(type(self.session) is SessionReference, "invalid_contract", "A validated Session reference is required.")
        opaque_id(self.queue_id)
        native_id(self.client_message_id)
        require(type(self.request_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", self.request_sha256),
                "invalid_contract", "A selected-request SHA256 is required.")
        if self.turn_id is not None:
            native_id(self.turn_id)
        if self.correlation_item_id is not None:
            opaque_id(self.correlation_item_id)
            require(self.turn_id is not None, "invalid_contract", "Observed correlation items require an exact native Turn.")

    def with_turn(self, turn_id, *, correlation_item_id=None):
        native_id(turn_id)
        require(self.turn_id is None or self.turn_id == turn_id, "turn_mismatch",
                "A native request reference cannot change its acknowledged Turn.")
        require(self.correlation_item_id is None or correlation_item_id in (None, self.correlation_item_id),
                "correlation_mismatch", "A native request reference cannot change its observed correlation item.")
        return replace(self, turn_id=turn_id,
                       correlation_item_id=correlation_item_id or self.correlation_item_id)

    def as_dict(self):
        result = {"schema": WIRE_VERSION, "session": self.session.as_dict(),
                "queue_id": self.queue_id, "client_message_id": self.client_message_id,
                "request_sha256": self.request_sha256, "turn_id": self.turn_id}
        if self.correlation_item_id is not None:
            result["correlation_item_id"] = self.correlation_item_id
        return result

    @classmethod
    def from_dict(cls, value):
        fields(value, ("schema", "session", "queue_id", "client_message_id", "request_sha256", "turn_id"),
               ("correlation_item_id",))
        require(value["schema"] == WIRE_VERSION, "unsupported_schema", "Unsupported request reference.")
        fields(value["session"], ("profile", "thread_id", "session_id", "cwd"), ("main_activation",))
        require("main_activation" not in value["session"] or value["session"]["main_activation"] is not None,
                "invalid_contract", "A supplied activation must identify an exact writer.")
        return cls(SessionReference(**value["session"]), value["queue_id"],
                   value["client_message_id"], value["request_sha256"], value["turn_id"],
                   value.get("correlation_item_id"))
