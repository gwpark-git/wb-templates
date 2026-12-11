"""Public progress from a single owned native turn, replayable across stdio calls.

The native ordered item list is the replay source. Store no activity or transcript
on disk. Only a cursor signing key lives in the operator's private receipt namespace.
"""
from collections import deque
import fcntl
import hashlib
import hmac
import os
import re
import secrets
import stat
import tempfile
import unicodedata

from ._files import open_directory
from .contracts import RequestReference, encoded
from .errors import WorkbenchError, require
from .workbench import TERMINAL

MAX_ROWS = 256
MAX_TEXT = 2048
MAX_PAGE = 32 * 1024
TOOLS = {
    "commandExecution": "Command activity", "mcpToolCall": "Workbench tool activity",
    "dynamicToolCall": "Tool activity", "fileChange": "File change activity",
    "webSearch": "Search activity", "imageView": "Image inspection",
    "collabAgentToolCall": "Agent collaboration",
}
# Withhold the whole item on suspect input; publishing a clipped prefix first
# could disclose a secret split across a display boundary.
SENSITIVE = re.compile(
    r"(?i)(?:\b(?:token|bearer|password|passwd|secret|credential|api[ _-]?key|"
    r"authorization|cookie|private[ _-]?key)\b|(?:sk-|gh[pousr]_|github_pat_)\w+|"
    r"[-\w+=]{32,}|[A-Z]:[\\/]|(?:^|[\s(\"'=])(?:[~/]|\.\.?/)|"
    r"\w+://|\S+@\S+\.\S+|[`<>{}\[\]]|\w\s*=\s*\S|\d+(?:\.\d+)?\s*,\s*\d+)"
)
CURSOR = re.compile(r"(\d{1,5})\.([0-9a-f]{32})\.([0-9a-f]{32})\Z")
ZERO = bytes(16)


def _key(directory):
    # One shared, immutable key per principal; atomic replace plus the directory
    # lock also protects separate short-lived SSH endpoint processes on first use.
    name = directory / "activity-cursor.key"
    with open_directory(directory) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            stream = os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
        except FileNotFoundError:
            key = secrets.token_bytes(32)
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
                try:
                    tmp.write(key)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    os.replace(tmp.name, name)
                finally:
                    if os.path.exists(tmp.name):
                        os.unlink(tmp.name)
            return key
        with stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and info.st_uid == os.getuid() and not info.st_mode & 0o077,
                    "activity_unavailable", "The activity cursor store is unavailable.")
            key = stream.read(33)
            require(len(key) == 32, "activity_unavailable", "The activity cursor store is unavailable.")
            return key


def _cursor(key, seq, prefix):
    body = f"{seq}.{prefix.hex()}"
    return body + "." + hmac.digest(key, body.encode(), "sha256")[:16].hex()


def _decode(key, token):
    if token is None:
        return 0, ZERO
    m = CURSOR.fullmatch(token) if type(token) is str and len(token) <= 72 else None
    require(m is not None, "invalid_activity_cursor", "Invalid request activity cursor.")
    seq, prefix = int(m[1]), bytes.fromhex(m[2])
    require(hmac.compare_digest(token, _cursor(key, seq, prefix)),
            "invalid_activity_cursor", "Invalid request activity cursor.")
    return seq, prefix


def _comment(text):
    if type(text) is not str or not text.strip():
        return None
    # Active markup, commands, paths, credentials and likely structured values
    # do not enter the public progress stream, even in Detailed mode.
    if len(text) > 32768 or SENSITIVE.search(text) or any(
        c not in "\r\n\t" and unicodedata.category(c).startswith("C") for c in text
    ):
        return "Commentary withheld from the activity panel."
    raw = " ".join(text.split()).encode("utf-8")
    if len(raw) > MAX_TEXT:
        return raw[:MAX_TEXT - 3].decode("utf-8", "ignore") + "…"
    return raw.decode("utf-8")


def _project(item, key):
    kind, identity = item.get("type"), item.get("id")
    if type(identity) is not str or not (0 < len(identity) <= 200) or type(kind) is not str:
        return None
    local_id = hmac.digest(key, identity.encode(), "sha256")[:16].hex()
    if kind == "agentMessage" and item.get("phase") == "commentary" and item.get("role", "assistant") == "assistant":
        text = _comment(item.get("text"))
        if text:
            return {"item": local_id, "revision": 1, "kind": "commentary", "state": "completed", "text": text}
    if kind in TOOLS:
        return {"item": local_id, "revision": 1, "kind": "tool", "state": "observed", "label": TOOLS[kind]}
    return None


def activity_page(*, wb, reference, handle, principal, directory, after=None, limit=16):
    """Call only after endpoint admission and principal-owned handle resolution."""
    require(type(limit) is int and 1 <= limit <= 32, "invalid_contract", "Activity page size must be 1–32.")
    scoped = hmac.digest(_key(directory), encoded(["activity.v1", principal, handle]), "sha256")
    offset, expected = _decode(scoped, after)
    result = {"request_handle": handle, "coverage": "pending_turn", "reason": None,
              "items": [], "next": after, "more": False, "sealed": False}

    def unavailable(reason):
        return {**result, "coverage": "unavailable", "reason": reason}

    try:
        # status() rechecks the admitted Profile/Session and reconciles the ACK.
        snapshot = wb.status(reference)
        ref = RequestReference.from_dict(snapshot["reference"])
        if ref.turn_id is None:
            return result
        sealed = snapshot["state"] in TERMINAL
        item_key = hmac.digest(scoped, ref.turn_id.encode(), "sha256")
        prefix = ZERO
        seen = set()
        rows = deque(maxlen=MAX_ROWS + 1)
        matched = False
        held = None
        terminal_tools = []
        seq = 0

        def append(item):
            nonlocal prefix, seq
            if item is None:
                return
            seq += 1
            item["seq"] = seq
            prefix = hashlib.sha256(prefix + encoded(item)).digest()[:16]
            rows.append((seq, prefix, item))

        for entry in wb._pages("items", ref.session.thread_id, ref.turn_id):
            if (type(entry) is not dict or entry.get("turnId") != ref.turn_id
                    or type(entry.get("item")) is not dict):
                return unavailable("ambiguous_turn")
            item = entry["item"]
            if item.get("type") == "userMessage":
                if (matched or item.get("clientId") != ref.client_message_id
                        or (ref.correlation_item_id and item.get("id") != ref.correlation_item_id)):
                    return unavailable("ambiguous_turn")
                matched = True
                continue
            if not matched:
                continue
            identity = item.get("id")
            if type(identity) is not str or not identity:
                continue
            if identity in seen:
                return unavailable("ambiguous_turn")
            seen.add(identity)
            # A later item delimits the preceding native message. Never publish
            # incremental text of an unfinished message from the snapshot API.
            append(held)
            held = None
            if entry.get("outputDeferred") is True:
                continue
            projected = _project(item, item_key)
            if projected and projected["kind"] == "commentary" and item.get("status") != "completed":
                held = projected
            else:
                append(projected)
                # Reconciled terminal tool states form a suffix. A tool can
                # finish after other items have already been exposed. Inserting
                # its changing state among those items would invalidate cursors.
                if sealed and projected and projected["kind"] == "tool":
                    status = item.get("status")
                    if status in ("completed", "failed", "declined"):
                        terminal_tools.append({**projected, "revision": 2, "state": status})
        if not matched:
            return unavailable("unattributed_input") if sealed else result
        if sealed:
            append(held)
            for final_tool in terminal_tools:
                append(final_tool)
    except WorkbenchError as error:
        if error.code == "correlation_ambiguous":
            return unavailable("ambiguous_turn")
        if error.code in {"history_bound", "result_too_large", "event_capacity", "message_too_large"}:
            return unavailable("source_limit")
        raise

    result.update(coverage="live", sealed=sealed)
    # Keep one extra prefix checkpoint to resume at the start of the window.
    floor, first_prefix = (rows[0][0], rows[0][1]) if len(rows) > MAX_ROWS else (0, ZERO)
    previous = ZERO if offset == 0 else next((digest for pos, digest, _ in rows if pos == offset), None)
    if offset < floor or previous != expected:
        reason = "window_expired" if offset < floor else "source_changed"
        return {**result, "coverage": "gap", "reason": reason, "sealed": False,
                "next": _cursor(scoped, floor, first_prefix), "more": True}
    size = 0
    for pos, digest, row in rows:
        if pos <= offset:
            continue
        row_bytes = len(encoded(row)) + 1
        if len(result["items"]) >= limit or size + row_bytes > MAX_PAGE - 1024:
            result.update(more=True, sealed=False)
            break
        result["items"].append(row)
        result["next"] = _cursor(scoped, pos, digest)
        size += row_bytes
    return result
