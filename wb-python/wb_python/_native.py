"""Closed native adapter with explicit version admission and bounded operations."""
from __future__ import annotations

import json
import re
import time

from .contracts import encoded
from .errors import WorkbenchError, require
from ._websocket import MAX_MESSAGE, UnixWebSocket

READ_METHODS = frozenset({"thread/read", "thread/queue/list", "thread/turns/list", "thread/items/list"})
WRITE_METHODS = frozenset({"thread/resume", "thread/queue/add", "thread/queue/start"})
NOTIFICATIONS = frozenset({"thread/status/changed", "thread/queue/changed", "turn/started", "turn/completed"})
SUPPORTED_NATIVE_VERSIONS = frozenset({"0.171.0", "0.172.0", "0.175.0", "0.179.0", "0.180.0"})


class NativeClient:
    """Private implementation. Public callers use Workbench's scoped operations."""
    read_methods = READ_METHODS
    write_methods = WRITE_METHODS
    user_agent_prefix = "codex-tui"
    versions = SUPPORTED_NATIVE_VERSIONS

    def __init__(self, socket_path, *, timeout=15.0, _transport=None):
        self._transport = _transport if _transport is not None else UnixWebSocket(socket_path, timeout=timeout)
        self._next_id = 0
        self._notifications = []
        self._timeout = timeout
        try:
            result = self._call("initialize", {"clientInfo": {"name": "wb-python", "version": "0.2.1"},
                                                 "capabilities": {"experimentalApi": True}})
            user_agent = result.get("userAgent", "")
            version = self._native_version(user_agent)
            require(version is not None and version.group(1) in self.versions,
                    "unsupported_native_version", "The native handshake does not match an admitted binary edition.")
            self.version = version.group(1)
            self.runtime_home = result.get("codexHome")
            self._transport.send_text(json.dumps({"method": "initialized"}))
        except Exception:
            self.close()
            raise

    def _native_version(self, user_agent):
        if not isinstance(user_agent, str):
            return None
        prefix = re.escape(self.user_agent_prefix)
        version = re.match(prefix + r"/([0-9]+\.[0-9]+\.[0-9]+)(?:\s|$)", user_agent)
        if version is None and self.user_agent_prefix == "codex-tui":
            # A direct 0.175.0 app-server uses the initializing client's name.
            return re.match(r"wb-python/(0\.175\.0)(?:\s|$)", user_agent)
        return version

    def _call(self, method, params):
        require(method == "initialize" or method in self.read_methods | self.write_methods,
                "unsupported_operation", "This native adapter has a closed method set.")
        self._next_id += 1
        identity = self._next_id
        mutation = method in self.write_methods
        attempted = False
        deadline = time.monotonic() + self._timeout
        packet = encoded({"id": identity, "method": method, "params": params})
        require(len(packet) <= MAX_MESSAGE, "native_frame_limit", "Prepared native RPC exceeds the 4 MiB frame limit.")
        try:
            attempted = True
            self._transport.send_text(packet.decode())
            for _ in range(2048):
                require(time.monotonic() < deadline, "native_timeout", "Native response deadline reached.")
                raw = self._transport.recv_text()
                value = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                require(type(value) is dict, "invalid_native_response", "Native response must be an object.")
                if "method" in value:
                    if "id" in value:
                        # Never acknowledge, approve or reinterpret a native review request.
                        raise WorkbenchError("native_review_required", "Complete this native request through its existing approval/review mechanism.")
                    if value["method"] in NOTIFICATIONS:
                        params = value.get("params", {})
                        require(type(params) is dict, "invalid_native_response", "Native event metadata must be an object.")
                        selected = {}
                        if type(params.get("threadId")) is str and len(params["threadId"]) <= 200:
                            selected["threadId"] = params["threadId"]
                        turn = params.get("turn")
                        turn_id = params.get("turnId") or (turn.get("id") if type(turn) is dict else None)
                        if type(turn_id) is str and len(turn_id) <= 200:
                            selected["turnId"] = turn_id
                        # Do not retain complete Turn/items, tool bodies or arbitrary
                        # provider metadata in an event buffer.
                        self._notifications.append({"method": value["method"], "params": selected})
                        require(len(self._notifications) <= 512 and len(encoded(self._notifications)) <= 65_536,
                                "event_capacity", "Read pending native event metadata before continuing.")
                    continue
                require(type(value.get("id")) is int and value["id"] == identity,
                        "response_mismatch", "Native response does not match the outstanding RPC.")
                if value.get("error") is not None:
                    raise WorkbenchError("native_rejected", "The native authority rejected this operation; no automatic retry is performed.")
                require(type(value.get("result")) is dict, "invalid_native_response", "Native result must be an object.")
                return value["result"]
            raise WorkbenchError("native_timeout", "Too many notifications before the native response.")
        except (OSError, ValueError, RecursionError, WorkbenchError) as error:
            if not (isinstance(error, WorkbenchError) and error.code == "native_rejected"):
                self.close()
            # A failed write/ack may have reached the server. Do not resubmit.
            if mutation and attempted and not (isinstance(error, WorkbenchError) and error.code == "native_rejected"):
                raise WorkbenchError("acceptance_unknown", "Native write acknowledgement is unavailable; inspect the original Session/queue and do not retry automatically.", acceptance_unknown=True) from None
            if isinstance(error, WorkbenchError):
                raise
            raise WorkbenchError("native_connection_error", "Native connection/JSON read failed; reconnect explicitly for snapshots.") from None

    def read_thread(self, thread_id):
        return self._member(self._call("thread/read", {"threadId": thread_id, "includeTurns": False}), "thread")

    def resume(self, thread_id):
        return self._member(self._call("thread/resume", {"threadId": thread_id, "excludeTurns": True}), "thread", mutation=True)

    @staticmethod
    def _member(result, key, *, mutation=False):
        if type(result.get(key)) is not dict:
            raise WorkbenchError("acceptance_unknown" if mutation else "invalid_native_response",
                                 "Native acknowledgement/result is missing its expected object; no retry is performed.",
                                 acceptance_unknown=mutation)
        return result[key]

    def queue(self, thread_id, cursor=None):
        return self._call("thread/queue/list", {"threadId": thread_id, "limit": 100, "cursor": cursor})

    def turns(self, thread_id, cursor=None):
        return self._call("thread/turns/list", {"threadId": thread_id, "limit": 100, "cursor": cursor,
                                                "itemsView": "summary", "sortDirection": "desc"})

    def items(self, thread_id, turn_id, cursor=None):
        params = {"threadId": thread_id, "limit": 100, "cursor": cursor,
                  "sortDirection": "desc" if turn_id is None else "asc"}
        if turn_id is not None:
            params["turnId"] = turn_id
        return self._call("thread/items/list", params)

    def submit(self, thread_id, client_message_id, specification):
        return self._member(self._call("thread/queue/add", {"threadId": thread_id,
                                               "clientUserMessageId": client_message_id,
                                               "input": specification.native_input()}), "queuedSubmission", mutation=True)

    def start(self, thread_id, queue_id):
        return self._member(self._call("thread/queue/start", {"threadId": thread_id, "queuedSubmissionId": queue_id}), "turn", mutation=True)

    def notifications(self):
        result, self._notifications = self._notifications, []
        return result

    def close(self):
        self._transport.close()
