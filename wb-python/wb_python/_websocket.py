"""Bounded RFC6455 text transport to an existing local Unix socket only.

No TCP listener, process launch, HTTP client, compression, binary messages,
credential discovery or reconnection/retry mechanism is provided.
"""
from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path
import socket
import stat
import struct
import time

from .errors import WorkbenchError, require

MAX_MESSAGE = 4_194_304
MAX_HEADER = 16_384
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class UnixWebSocket:
    def __init__(self, path, *, timeout=15.0, _peer_uid=None, _verify_peer=None):
        require(type(timeout) in (int, float) and 0 < timeout <= 120,
                "invalid_configuration", "Connection timeout must be positive and bounded.")
        p = Path(path)
        require(p.is_absolute(), "invalid_configuration", "Select an existing absolute Unix socket.")
        try:
            info = p.lstat()
            require(stat.S_ISSOCK(info.st_mode) and info.st_uid == (os.getuid() if _peer_uid is None else _peer_uid)
                    and not info.st_mode & 0o077,
                    "unsafe_socket", "The existing Unix socket must be private and owned by this user.")
            self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._timeout = timeout
            self._deadline = time.monotonic() + timeout
            self._socket.settimeout(timeout)
            self._socket.connect(str(p))
            if _verify_peer is not None:
                _verify_peer(self._socket)
            self._buffer = bytearray()
            self._closed = False
            self._handshake()
        except (OSError, WorkbenchError) as error:
            if hasattr(self, "_socket"):
                self._socket.close()
            if isinstance(error, WorkbenchError):
                raise
            raise WorkbenchError("connection_failed", "Cannot connect to the selected existing native socket.") from None

    def _recv(self, maximum):
        deadline = getattr(self, "_deadline", None)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            require(remaining > 0, "native_timeout", "Native message deadline reached.")
            self._socket.settimeout(remaining)
        return self._socket.recv(maximum)

    def _read(self, count):
        while len(self._buffer) < count:
            block = self._recv(min(65536, count - len(self._buffer)))
            if not block:
                raise WorkbenchError("connection_closed", "The native connection closed.")
            self._buffer.extend(block)
        result = bytes(self._buffer[:count])
        del self._buffer[:count]
        return result

    def _handshake(self):
        nonce = base64.b64encode(os.urandom(16)).decode("ascii")
        request = ("GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
                   "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                   f"Sec-WebSocket-Key: {nonce}\r\n\r\n").encode("ascii")
        self._socket.sendall(request)
        while b"\r\n\r\n" not in self._buffer:
            require(len(self._buffer) < MAX_HEADER, "invalid_handshake", "Native handshake headers exceed the bound.")
            data = self._recv(min(4096, MAX_HEADER - len(self._buffer)))
            require(bool(data), "invalid_handshake", "Native handshake ended before the headers.")
            self._buffer.extend(data)
        raw, remainder = bytes(self._buffer).split(b"\r\n\r\n", 1)
        self._buffer = bytearray(remainder)
        try:
            lines = raw.decode("ascii").split("\r\n")
            require(lines[0].split(" ", 2)[:2] == ["HTTP/1.1", "101"],
                    "invalid_handshake", "Native endpoint did not upgrade the connection.")
            headers = {}
            for line in lines[1:]:
                name, value = line.split(":", 1)
                name = name.strip().lower()
                require(name not in headers, "invalid_handshake", "Duplicate handshake header.")
                headers[name] = value.strip()
            expected = base64.b64encode(hashlib.sha1((nonce + GUID).encode("ascii")).digest()).decode("ascii")
            require(headers.get("sec-websocket-accept") == expected,
                    "invalid_handshake", "Native WebSocket accept nonce does not match.")
            require(headers.get("upgrade", "").lower() == "websocket"
                    and "upgrade" in {s.strip().lower() for s in headers.get("connection", "").split(",")}
                    and "sec-websocket-extensions" not in headers,
                    "invalid_handshake", "Unsupported native WebSocket upgrade.")
        except (ValueError, UnicodeError):
            raise WorkbenchError("invalid_handshake", "Malformed native WebSocket handshake.") from None

    def _send_frame(self, opcode, data):
        require(len(data) <= MAX_MESSAGE, "message_too_large", "Native frame exceeds the byte bound.")
        mask = os.urandom(4)
        size = len(data)
        if size < 126:
            header = bytes([0x80 | opcode, 0x80 | size])
        elif size <= 65535:
            header = bytes([0x80 | opcode, 0x80 | 126]) + struct.pack("!H", size)
        else:
            header = bytes([0x80 | opcode, 0x80 | 127]) + struct.pack("!Q", size)
        masked = bytes(value ^ mask[i % 4] for i, value in enumerate(data))
        self._socket.settimeout(getattr(self, "_timeout", 15.0))
        self._socket.sendall(header + mask + masked)

    def send_text(self, text):
        require(not self._closed, "connection_closed", "The native connection is closed.")
        self._send_frame(1, text.encode("utf-8"))

    def recv_text(self):
        self._deadline = time.monotonic() + getattr(self, "_timeout", 15.0)
        message = bytearray()
        fragmented = False
        frames = 0
        while True:
            frames += 1
            require(frames <= 4096, "invalid_frame", "Too many frames in one native message.")
            first, second = self._read(2)
            fin, opcode = bool(first & 128), first & 15
            require(first & 0x70 == 0 and not second & 128,
                    "invalid_frame", "Unsupported reserved bits or masked server frame.")
            size = second & 127
            if size == 126:
                size = struct.unpack("!H", self._read(2))[0]
                require(size >= 126, "invalid_frame", "Noncanonical frame length.")
            elif size == 127:
                size = struct.unpack("!Q", self._read(8))[0]
                require(65536 <= size < 2**63, "invalid_frame", "Noncanonical frame length.")
            require(size <= MAX_MESSAGE, "message_too_large", "Native frame exceeds the byte bound.")
            require(opcode in (0, 1, 8, 9, 10), "invalid_frame", "Unsupported native frame opcode.")
            if opcode >= 8:
                require(fin and size <= 125, "invalid_frame", "Invalid native control frame.")
            else:
                require(len(message) + size <= MAX_MESSAGE, "message_too_large", "Native message exceeds the byte bound.")
            data = self._read(size)
            if opcode == 8:
                require(len(data) != 1, "invalid_frame", "Malformed native close payload.")
                if data:
                    code = struct.unpack("!H", data[:2])[0]
                    require(code in (1000, 1001, 1002, 1003, 1007, 1008, 1009, 1010, 1011, 1012, 1013, 1014)
                            or 3000 <= code <= 4999, "invalid_frame", "Invalid close status.")
                    try:
                        data[2:].decode("utf-8")
                    except UnicodeError:
                        raise WorkbenchError("invalid_frame", "Invalid close text.") from None
                self._send_frame(8, data)
                self._closed = True
                raise WorkbenchError("connection_closed", "The native endpoint closed the connection.")
            if opcode == 9:
                self._send_frame(10, data)
                continue
            if opcode == 10:
                continue
            require((opcode == 0 and fragmented) or (opcode == 1 and not fragmented),
                    "invalid_frame", "Unexpected continuation or interleaved native message.")
            message.extend(data)
            fragmented = not fin
            if fin:
                try:
                    return message.decode("utf-8")
                except UnicodeError:
                    raise WorkbenchError("invalid_frame", "Native text is not valid UTF8.") from None

    def close(self):
        if not getattr(self, "_closed", True):
            try:
                self._send_frame(8, struct.pack("!H", 1000))
            except OSError:
                pass
        self._closed = True
        self._socket.close()
