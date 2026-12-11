"""Selected bounded local files; no directory crawl or general remote file API."""
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import stat

from .errors import WorkbenchError, require


def no_links(path):
    path = Path(os.path.abspath(path))
    for part in (*reversed(path.parents), path):
        try:
            mode = part.lstat().st_mode
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(mode), "unsafe_path", "Symlink routes are not accepted.")
    return path


def read_regular(path, maximum=1_048_576):
    path = no_links(path)
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    "unsafe_path", "A regular single-link file is required.")
            raw = stream.read(-1 if maximum is None else maximum + 1)
        require(maximum is None or len(raw) <= maximum, "file_too_large", "The selected file exceeds its byte bound.")
        return raw
    except OSError as error:
        failure = WorkbenchError("file_unavailable", "The selected local file is unavailable.")
        failure.io_errno = error.errno
        raise failure from None


@contextmanager
def open_directory(root, parts=(), *, identity=None):
    """Bind each component to an opened directory without following symlinks."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as opened:
        descriptor = os.open(root, flags)
        opened.callback(os.close, descriptor)
        if identity is not None:
            info = os.fstat(descriptor)
            require((info.st_dev, info.st_ino) == identity, "unsafe_path", "The selected root changed.")
        for part in parts:
            descriptor = os.open(part, flags, dir_fd=descriptor)
            opened.callback(os.close, descriptor)
        yield descriptor


@contextmanager
def open_regular_at(directory, name):
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                "unsafe_path", "A regular single-link file is required.")
        yield stream


def read_at(directory, name, maximum):
    with open_regular_at(directory, name) as stream:
        raw = stream.read(-1 if maximum is None else maximum + 1)
    require(maximum is None or len(raw) <= maximum, "file_too_large", "The selected file exceeds its byte bound.")
    return raw
