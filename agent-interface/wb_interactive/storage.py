"""Local atomic records. These filesystem checks are not a hostile-owner sandbox."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
from datetime import datetime, timezone

from .contracts import ProtocolError, token


def now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def no_links(path):
    path = Path(path).absolute()
    for item in (*reversed(path.parents), path):
        try:
            mode = item.lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode):
            raise ProtocolError("unsafe_path", "Symbolic link storage routes are not supported.")
    return path


def read_json(path):
    data = read_regular(path, 4 * 1024 * 1024)
    try:
        return json.loads(data)
    except (ValueError, UnicodeError):
        raise ProtocolError("invalid_record", "A task record is unavailable or invalid.") from None


def read_regular(path, limit, *, unavailable="invalid_record"):
    path = no_links(path)
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ProtocolError("unsafe_path", "Only regular files are accepted by this bounded reader.")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ProtocolError("unsafe_path", "The opened resource is not a regular file.")
            data = stream.read(limit + 1)
    except OSError:
        raise ProtocolError(unavailable, "An approved regular file is unavailable.") from None
    if len(data) > limit:
        raise ProtocolError("resource_too_large", "A regular file exceeds the bounded read size.")
    return data


def atomic_json(path, value):
    no_links(path)
    data = encoded(value)
    fd, temporary = tempfile.mkstemp(prefix=".record-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def locked(directory):
    path = no_links(directory / ".lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def task_directory(root, task_id):
    token(task_id)
    path = no_links(root / task_id)
    if not path.is_dir():
        raise ProtocolError("unknown_task", "The requested task does not exist in this store.")
    return path


def event(state, code):
    state["logs"].append({"at": now(), "event": code})
    state["updated_at"] = now()


def public_status(state):
    return {key: state[key] for key in ("task_id", "state", "progress", "created_at", "updated_at")}
