"""Attended Unix-socket entry to one operator-selected native Codex Main."""

import argparse
import asyncio
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import select
import signal
import socket
import stat

from tornado.httpserver import HTTPServer
from tornado.web import Application, HTTPError, RequestHandler
from tornado.websocket import WebSocketClosedError, WebSocketHandler

from .contracts import native_id
from .errors import WorkbenchError, require
from .managed import ManagedStudies
from .managed_broker import peer_uid
from ._main_session import MainSession

# These UI inventories describe this entry's exposed capabilities. Never send
# the worker's account, plugin catalogue, private config or other Threads.
UI_RESPONSES = {
    "account/read": {"account": None, "requiresOpenaiAuth": False},
    "account/bedrock/checkGovCloudRequirements": {"isGovCloud": False, "shouldWarn": False},
    "configRequirements/read": {"requirements": None},
    "collaborationMode/list": {"data": []},
    "hooks/list": {"data": []},
    "skills/list": {"data": []},
    "plugin/installed": {"marketplaces": [], "marketplaceLoadErrors": []},
    "thread/list": {"data": [], "readStates": {}, "nextCursor": None},
}
EVENTS = {
    "turn/started",
    "turn/completed",
    "item/started",
    "item/completed",
    "item/agentMessage/delta",
    "thread/status/changed",
}
INPUT_LIMIT = 96 * 1024


class Deployment:
    def __init__(self, policy, profile, client_uid):
        self.policy = policy
        self.profile = profile
        self.client_uid = client_uid
        self.clients = 0
        self.settlements = {}

    @contextmanager
    def connect(self):
        with ManagedStudies.from_policy(self.policy) as studies:
            require(
                self.client_uid not in (0, os.geteuid(), studies._route["worker_uid"])
                and studies._route.get("origin", "operator") in ("operator", "main"),
                "unsafe_policy",
                "Use a separate Main client and an operator deployment.",
            )
            yield MainSession(studies, self.profile)

    async def settle(self, operation, context, main):
        # Keep the original operation under observation after a UI disconnect.
        # An interrupted broker recovers the durable operation via main_result.
        try:
            for wait in range(120):
                result = await asyncio.to_thread(main.result, operation)
                if result.get("state") in (
                    "completed",
                    "failed",
                    "interrupted",
                    "SETTLED",
                    "CANCELLED",
                ):
                    return
                await asyncio.sleep(min(5, 0.25 * (wait + 1)))
        except (ValueError, KeyError, OSError):
            pass
        finally:
            context.__exit__(None, None, None)
            self.settlements.pop(operation, None)
        logging.getLogger(__name__).warning(
            "Reconcile Main operation %s through its owner.", operation
        )

    def entry(self):
        with self.connect() as main:
            return main.entry()

    def authorize(self, handler):
        sock = handler.request.connection.stream.socket
        if (
            sock.family != socket.AF_UNIX
            or peer_uid(sock) != self.client_uid
            or handler.request.headers.get("Origin")
        ):
            raise HTTPError(403)


class MainEntry(RequestHandler):
    def initialize(self, deployment):
        self.deployment = deployment

    async def get(self):
        self.deployment.authorize(self)
        try:
            self.set_header("Cache-Control", "no-store")
            self.finish(await asyncio.to_thread(self.deployment.entry))
        except (ValueError, KeyError, OSError):
            raise HTTPError(409, reason="Selected Main unavailable") from None


def require_target(main, params):
    require(
        params.get("threadId") == main.thread,
        "managed_destination_changed",
        "This entry is bound to the selected Main.",
    )


def start_text(main, params):
    require_target(main, params)
    operation = native_id(params.get("clientUserMessageId"))
    parts = params.get("input")
    require(
        type(parts) is list
        and len(parts) == 1
        and type(parts[0]) is dict
        and parts[0].keys() <= {"type", "text", "text_elements"}
        and parts[0].get("type") == "text"
        and not parts[0].get("text_elements")
        and type(parts[0].get("text")) is str
        and params.get("turnTrigger") in (None, "user"),
        "unsupported_operation",
        "Only an explicit plain-text Main request is supported.",
    )
    # The TUI supplies model/cwd defaults. The broker reconstructs every effect
    # from its pinned deployment and refuses requests for a different scope.
    used = {k for k, value in params.items() if value is not None}
    allowed = {
        "input",
        "threadId",
        "clientUserMessageId",
        "turnTrigger",
        "model",
        "cwd",
        "approvalPolicy",
        "collaborationMode",
        "serviceTier",
        "runtimeWorkspaceRoots",
        "approvalsReviewer",
    }
    require(
        used <= allowed
        and params.get("runtimeWorkspaceRoots") in (None, [main.cwd])
        and params.get("approvalsReviewer") in (None, "user")
        and params.get("serviceTier") in (None, "default")
        and params.get("model") in (None, main.studies._route["model"])
        and params.get("cwd") in (None, main.cwd)
        and params.get("approvalPolicy") in (None, "never"),
        "unsupported_operation",
        "Unsupported override for the selected Main.",
    )
    mode = params.get("collaborationMode")
    if mode is not None:
        settings = mode.get("settings", {}) if isinstance(mode, dict) else {}
        require(
            isinstance(mode, dict)
            and mode.get("mode") == "default"
            and isinstance(settings, dict)
            and settings.get("model") in (None, main.studies._route["model"])
            and not any(v is not None for k, v in settings.items() if k != "model"),
            "unsupported_operation",
            "Unsupported collaboration settings.",
        )
    return operation, parts[0]["text"]


def read_event(transport):
    if not transport._buffer and not select.select([transport._socket], [], [], 1.0)[0]:
        return None
    packet = json.loads(transport.recv_text())
    if not isinstance(packet, dict):
        raise ValueError("Invalid native event.")
    if "id" in packet and "method" in packet:
        raise WorkbenchError(
            "native_review_required", "Handle the native review through its qualified operator."
        )
    return packet


class MainTUI(WebSocketHandler):
    def initialize(self, deployment):
        self.deployment = deployment
        self.context = None
        self.reader = None
        self.event_task = None
        self.counted = False
        self.finished = False
        self.initialized = False
        self.io_lock = asyncio.Lock()

    def prepare(self):
        self.deployment.authorize(self)

    async def open(self):
        if self.deployment.clients >= 4:
            self.close(1013, "Main connection limit")
            return
        self.deployment.clients += 1
        self.counted = True
        self.context = self.deployment.connect()
        try:
            self.main = await asyncio.to_thread(self.context.__enter__)
        except (ValueError, OSError, KeyError):
            self.context = None
            self.close(1008, "Selected Main unavailable")

    async def on_message(self, raw):
        if self.finished or self.context is None:
            return
        identity = None
        method = None
        try:
            require(type(raw) is str, "invalid_contract", "Expected a native text packet.")
            req = json.loads(raw)
            require(type(req) is dict, "invalid_contract", "Expected an RPC object.")
            identity = req.get("id")
            method = req.get("method")
            if identity is None and method == "initialized":
                return
            require(
                (type(identity) is int or type(identity) is str and 0 < len(identity) <= 128)
                and type(method) is str,
                "invalid_contract",
                "Invalid request.",
            )
            params = req.get("params", {})
            require(type(params) is dict, "invalid_contract", "Invalid request parameters.")
            async with self.io_lock:
                result = await asyncio.to_thread(self.dispatch, method, params)
            if method == "turn/start":
                receipt, operation, context, selected = result
                if (
                    receipt["state"] in ("EXECUTING", "ACCEPTED")
                    and operation not in self.deployment.settlements
                ):
                    self.deployment.settlements[operation] = asyncio.create_task(
                        self.deployment.settle(operation, context, selected)
                    )
                else:
                    context.__exit__(None, None, None)
                if not receipt.get("turn"):
                    await self.write_message(
                        {
                            "id": identity,
                            "error": {
                                "code": -32000,
                                "message": "Main operation " + receipt["state"],
                                "data": {"operation": operation},
                            },
                        }
                    )
                    return
                result = {"turn": {"id": receipt["turn"], "status": "inProgress", "items": []}}
                if receipt["state"] == "SETTLED":
                    # An idempotent replay gets the actual terminal native state.
                    row = await asyncio.to_thread(self.main.read, True)
                    terminal = next((t for t in row["turns"] if t["id"] == receipt["turn"]), None)
                    require(
                        terminal is not None, "managed_unavailable", "Terminal Turn is unavailable."
                    )
                    result["turn"] = terminal
            await self.write_message({"id": identity, "result": result})
            if method == "thread/resume" and self.event_task is None:
                self.event_task = asyncio.create_task(self.events())
        except (ValueError, KeyError, TypeError, RecursionError, OSError) as exc:
            code = exc.code if isinstance(exc, WorkbenchError) else "managed_unavailable"
            if self.ws_connection and not self.finished:
                if method == "turn/start" and code == "managed_main_closed":
                    await self.write_message(
                        {
                            "method": "warning",
                            "params": {
                                "threadId": self.main.thread,
                                "message": "The Session Profile is closed to new work. This Main request was refused.",
                            },
                        }
                    )
                await self.write_message(
                    {"id": identity, "error": {"code": -32000, "message": code}}
                )

    def dispatch(self, method, params):
        main = self.main
        if method == "initialize":
            require(not self.initialized, "invalid_contract", "Already initialized.")
            main.entry()
            self.initialized = True
            return {
                "userAgent": "wb-managed-main/" + main.studies._worker().version,
                "codexHome": main.studies._route["runtime_home"],
                "platformFamily": "unix",
                "platformOs": "linux",
            }
        require(self.initialized, "invalid_contract", "Initialize first.")
        if method == "config/read":
            return {"config": {"model": main.studies._route["model"]}, "origins": {}}
        if method == "model/list":
            model = main.studies._route["model"]
            return {
                "data": [
                    {
                        "id": model,
                        "model": model,
                        "displayName": model,
                        "description": model,
                        "hidden": False,
                        "isDefault": True,
                        "defaultReasoningEffort": "medium",
                        "supportedReasoningEfforts": [
                            {"reasoningEffort": "medium", "description": "Default"}
                        ],
                    }
                ],
                "nextCursor": None,
            }
        if method in UI_RESPONSES:
            return UI_RESPONSES[method]
        if method == "thread/loaded/list":
            return {"data": [main.thread] if main.loaded() else [], "nextCursor": None}
        require_target(main, params)
        if method == "thread/read":
            row = (
                main.read(include_turns=True)
                if params.get("includeTurns") is True
                else main.metadata()
            )
            return {"thread": row}
        if method == "thread/resume":
            require(self.reader is None, "already_attached", "Main already attached.")
            require(
                not any(
                    params.get(k) is not None
                    for k in (
                        "path",
                        "history",
                        "baseInstructions",
                        "developerInstructions",
                        "config",
                    )
                ),
                "unsupported_operation",
                "Select the original Main.",
            )
            context = self.deployment.connect()
            subscriber = context.__enter__()
            try:
                require(
                    subscriber.entry() == main.entry(),
                    "managed_destination_changed",
                    "Entry changed.",
                )
                result = subscriber.resume()
            except BaseException:
                context.__exit__(None, None, None)
                raise
            self.reader = context, subscriber
            return result
        require(self.reader is not None, "managed_unavailable", "Attach to the Main first.")
        if method in ("thread/turns/list", "thread/items/list"):
            # Preserve native cursors and summary semantics on the single admitted Thread.
            keys = (
                {"threadId", "limit", "cursor", "sortDirection", "itemsView"}
                if method == "thread/turns/list"
                else {"threadId", "turnId", "limit", "cursor", "sortDirection"}
            )
            clean = {k: v for k, v in params.items() if k in keys}
            return main.page(method, clean)
        if method == "turn/start":
            operation, message = start_text(main, params)
            context = self.deployment.connect()
            selected = context.__enter__()
            try:
                require(
                    selected.entry() == main.entry(),
                    "managed_destination_changed",
                    "Entry changed.",
                )
                receipt = selected.submit(operation, message)
            except BaseException:
                context.__exit__(None, None, None)
                raise
            return receipt, operation, context, selected
        raise WorkbenchError(
            "unsupported_operation", "Unavailable through the selected Main entry."
        )

    async def events(self):
        # The resumed connection is the subscription. Other calls use a distinct
        # verified native link. The worker's notifications carry the real Turn IDs.
        _, subscriber = self.reader
        transport = subscriber.studies._worker()._transport
        try:
            while not self.finished:
                msg = await asyncio.to_thread(read_event, transport)
                if self.finished:
                    break
                if not msg or msg.get("method") not in EVENTS or "id" in msg:
                    continue
                params = msg.get("params", {})
                if params.get("threadId") != self.main.thread:
                    continue
                if msg["method"] in ("item/started", "item/completed") and params.get(
                    "item", {}
                ).get("type") not in ("agentMessage", "userMessage"):
                    continue
                async with self.io_lock:
                    with self.main.view_guard():
                        written = self.write_message(msg)
                    await written
        except (ValueError, KeyError, TypeError, OSError, WebSocketClosedError):
            if not self.finished:
                self.close(1008, "Main observation unavailable")

    def on_close(self):
        self.finished = True
        asyncio.create_task(self.cleanup())

    async def cleanup(self):
        if self.event_task is not None:
            await self.event_task
        async with self.io_lock:
            if self.reader:
                self.reader[0].__exit__(None, None, None)
            if self.context:
                self.context.__exit__(None, None, None)
        if self.counted:
            self.deployment.clients -= 1


async def serve(path, deployment):
    # bind(), without unlink or replacement, preserves an existing listener.
    path = Path(path)
    require(
        path.is_absolute() and path.parent.resolve(strict=True) == path.parent,
        "unsafe_policy",
        "Select a canonical operator-owned socket directory.",
    )
    for parent in (path.parent, *path.parent.parents):
        info = parent.stat()
        require(
            info.st_uid in (0, os.geteuid())
            and (
                not info.st_mode & 0o022 or (parent != path.parent and info.st_mode & stat.S_ISVTX)
            ),
            "unsafe_policy",
            "Socket directory must be protected.",
        )
    deployment.entry()
    settings = dict(deployment=deployment)
    app = Application(
        [(r"/main", MainEntry, settings), (r"/rpc", MainTUI, settings)],
        websocket_max_message_size=INPUT_LIMIT,
    )
    server = HTTPServer(app, max_buffer_size=INPUT_LIMIT, max_body_size=INPUT_LIMIT)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        inode = path.lstat().st_ino
        try:
            os.chmod(path, 0o666)  # Kernel peer identity is checked before HTTP/WS access.
            listener.listen(8)
            listener.setblocking(False)
            server.add_socket(listener)
            shutdown = asyncio.Event()
            loop = asyncio.get_running_loop()
            loop.add_signal_handler(signal.SIGTERM, shutdown.set)
            try:
                await shutdown.wait()
            finally:
                loop.remove_signal_handler(signal.SIGTERM)
        finally:
            server.stop()
            if path.exists() and path.lstat().st_ino == inode:
                path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--client-uid", type=int, required=True)
    args = parser.parse_args()
    asyncio.run(serve(args.socket, Deployment(args.policy, args.profile, args.client_uid)))


if __name__ == "__main__":
    main()
