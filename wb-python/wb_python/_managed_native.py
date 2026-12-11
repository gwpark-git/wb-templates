"""Pinned private app-server connection for a separately confined local worker."""

import functools
import hashlib
import os
from pathlib import Path
import socket
import stat
import struct
import tomllib

from ._files import no_links, read_regular
from ._native import NativeClient
from ._websocket import UnixWebSocket
from .contracts import native_id
from .errors import WorkbenchError, require
from .workbench import thread_state


@functools.lru_cache(maxsize=8)
def _binary_digest(path, identity):
    with open(path, "rb") as binary:
        info = os.fstat(binary.fileno())
        require(
            identity == (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size),
            "managed_peer_changed",
            "Runtime executable changed during selection.",
        )
        return hashlib.file_digest(binary, "sha256").hexdigest()


class ManagedNative(NativeClient):
    read_methods = NativeClient.read_methods | {"thread/loaded/list", "thread/list"}
    write_methods = frozenset(
        {"thread/start", "turn/start", "thread/archive", "thread/resume"}
    )
    user_agent_prefix = "wb-python"
    versions = {"0.172.0", "0.173.0", "0.175.0"}

    def __init__(self, route):
        self.route = route
        self._check_config()
        require(
            hasattr(socket, "SO_PEERCRED"),
            "managed_peer_unavailable",
            "Local worker identity observation is unavailable.",
        )
        transport = UnixWebSocket(
            no_links(route["native_socket"]),
            _peer_uid=route["worker_uid"],
            _verify_peer=self._verify_peer,
        )
        super().__init__(None, _transport=transport)
        if self.runtime_home != route["runtime_home"]:
            self.close()
            raise WorkbenchError(
                "managed_peer_changed",
                "Native runtime home differs from the enrolled destination.",
            )

    def _verify_peer(self, sock):
        pid, uid, _ = struct.unpack(
            "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        require(
            uid == self.route["worker_uid"] and uid > 0 and uid != os.geteuid(),
            "managed_peer_changed",
            "The native worker must use its distinct enrolled credentials.",
        )
        try:
            proc = Path("/proc") / str(pid) / "exe"
            path = no_links(self.route["native_executable"])
            info = path.stat()
            require(
                proc.samefile(path) and stat.S_ISREG(info.st_mode),
                "managed_peer_changed",
                "Unexpected native executable.",
            )
            identity = (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)
            require(
                _binary_digest(path, identity) == self.route["native_sha256"],
                "managed_peer_changed",
                "Native executable edition changed.",
            )
        except OSError:
            raise WorkbenchError(
                "managed_peer_unavailable",
                "Cannot verify the private worker executable.",
            ) from None

    def _check_config(self):
        raw = read_regular(Path(self.route["runtime_home"]) / "config.toml", 262144)
        require(
            hashlib.sha256(raw).hexdigest() == self.route["config_sha256"],
            "managed_route_changed",
            "Runtime configuration edition changed.",
        )
        conf = tomllib.loads(raw.decode())
        scope = conf.get("permissions", {}).get("wb-study", {})
        require(
            scope.get("filesystem") == {":workspace_roots": "write"}
            and scope.get("network") == {"enabled": False}
            and "extends" not in scope
            and not scope.get("workspace_roots")
            and not conf.get("mcp_servers")
            and not conf.get("plugins")
            and conf.get("web_search") == "disabled"
            and set(conf.get("features", {}))
            <= {
                "shell_tool",
                "multi_agent",
                "view_image",
                "goals",
                "image_generation",
                "default_mode_request_user_input",
            }
            and conf.get("features", {}).get("shell_tool") is False
            and all(
                conf.get("features", {}).get(k) is False
                for k in (
                    "multi_agent",
                    "view_image",
                    "goals",
                    "image_generation",
                    "default_mode_request_user_input",
                )
            ),
            "managed_scope_invalid",
            "The enrolled worker needs confined filesystem, tool and network settings.",
        )

    def _thread_options(self, cwd):
        return {
            "cwd": cwd,
            "runtimeWorkspaceRoots": [cwd],
            "model": self.route["model"],
            "modelProvider": self.route["provider"],
            "permissions": "wb-study",
            "approvalPolicy": "never",
            "config": {
                "project_doc_max_bytes": 0,
                "web_search": "disabled",
                "features.shell_tool": False,
                "features.multi_agent": False,
            },
        }

    def _check_permissions(self, result, cwd):
        sandbox = result.get("sandbox", {})
        require(
            result.get("runtimeWorkspaceRoots") == [cwd]
            and result.get("cwd") == cwd
            and result.get("approvalPolicy") == "never"
            and result.get("instructionSources") == []
            and result.get("activePermissionProfile", {}).get("id") == "wb-study"
            and sandbox.get("type") == "workspaceWrite"
            and sandbox.get("writableRoots") == []
            and sandbox.get("networkAccess") is False
            and sandbox.get("excludeSlashTmp") is True
            and sandbox.get("excludeTmpdirEnvVar") is True,
            "managed_scope_invalid",
            "Native permission or instruction-source readback differs.",
        )

    def launch(self, cwd, *, settings=None):
        opts = dict(
            self._thread_options(cwd),
            baseInstructions="Answer the selected study request using only the explicitly supplied text.",
            developerInstructions="Work only on the current investigation. Do not invoke tools or delegate.",
            allowProviderModelFallback=False,
            selectedCapabilityRoots=[],
            dynamicTools=[],
            ephemeral=False,
        )
        if settings is not None:
            opts["model"] = settings["model"]
            if settings["effort"] is not None:
                opts["config"]["model_reasoning_effort"] = settings["effort"]
        result = self._call("thread/start", opts)
        worker = self._member(result, "thread", mutation=True)
        self._check_permissions(result, cwd)
        require(
            not worker.get("parentThreadId")
            and not worker.get("forkedFromId")
            and not worker.get("attachedToThreadId")
            and worker.get("ephemeral") is False
            and not worker.get("turns"),
            "managed_scope_invalid",
            "New native context or permission readback differs.",
        )
        thread, session = native_id(worker["id"]), native_id(worker["sessionId"])
        self.verify(thread, session, cwd, settings=settings)
        response = {"thread": thread, "session": session}
        if settings is not None:
            actual = {"model": result.get("model"), "provider": result.get("modelProvider"),
                      "effort": result.get("reasoningEffort")}
            require(actual["model"] == settings["model"] and actual["provider"] == settings["provider"]
                    and actual["effort"] == settings["effort"],
                    "managed_setting_mismatch", "Native startup did not confirm the admitted study configuration.")
            response["settings"] = actual
        return response

    def resume(self, thread_id):
        raise WorkbenchError(
            "managed_route_required", "Use the admitted operator Main session."
        )

    @property
    def closed(self):
        return self._transport._closed

    def resume_main(self, thread, session, cwd):
        self.verify_main_entry(thread, session, cwd)
        opts = dict(
            self._thread_options(cwd), threadId=thread, excludeTurns=False,
            baseInstructions="You are the Main Thread of the selected Session Profile. Coordinate its research.",
            developerInstructions=(
                "Use the Profile's admitted Affiliated Agent route for requested assignments and results. "
                "Handle external interface requests within the Profile's current grants. "
                "Report unavailable operations accurately. A proposal requires an owner receipt before reporting execution."
            ),
        )
        result = self._call("thread/resume", opts)
        worker = self._member(result, "thread", mutation=True)
        self._check_permissions(result, cwd)
        require(
            result.get("model") == self.route["model"]
            and result.get("modelProvider") == self.route["provider"],
            "managed_destination_changed",
            "Resumed model or provider differs.",
        )
        self._check_thread(worker, thread, session, cwd)
        require(
            thread_state(worker)[0] in ("idle", "active"),
            "managed_main_unloaded",
            "The resumed native Main is unavailable.",
        )
        return result

    def verify_main_entry(self, thread, session, cwd):
        """Identify a persisted Main without loading it or releasing native history."""
        self._check_config()
        require(
            not self.archived(thread, session, cwd),
            "managed_main_archived",
            "The enrolled native Main is archived.",
        )
        current = self.read_thread(thread)
        if thread_state(current)[0] != "notLoaded":
            self._check_thread(current, thread, session, cwd)
            return current
        # A restarted worker omits live environment fields on persisted threads.
        # Missing fields are admissible solely to identify the explicit resume target.
        environments = [
            {"environmentId": "local", "cwd": cwd, "runtimeWorkspaceRoots": [cwd]}
        ]
        require(
            current.get("id") == thread
            and current.get("sessionId") == session
            and current.get("cwd") == cwd
            and current.get("modelProvider") == self.route["provider"]
            and current.get("model") in (None, self.route["model"])
            and current.get("environments") in (None, environments)
            and not self.loaded(thread)
            and self._listed(thread, session, cwd, archived=False),
            "managed_destination_changed",
            "Persisted Main metadata or unarchived identity differs.",
        )
        return current

    def selected_thread(self, thread, session, cwd, *, include_turns=False, settings=None):
        self._check_config()
        current = self._member(
            self._call(
                "thread/read",
                {
                    "threadId": thread,
                    "includeTurns": include_turns,
                },
            ),
            "thread",
        )
        self._check_thread(current, thread, session, cwd, settings=settings)
        return current

    def _check_thread(self, current, thread, session, cwd, *, settings=None):
        model = self.route["model"] if settings is None else settings["model"]
        require(
            current.get("id") == thread
            and current.get("sessionId") == session
            and current.get("cwd") == cwd
            and current.get("modelProvider") == self.route["provider"]
            and current.get("model") == model
            and current.get("environments")
            == [{"environmentId": "local", "cwd": cwd, "runtimeWorkspaceRoots": [cwd]}],
            "managed_destination_changed",
            "Native identity, execution scope, model or provider changed.",
        )
        thread_state(current)

    def verify(self, thread, session, cwd, *, settings=None):
        current = self.selected_thread(thread, session, cwd, settings=settings)
        return thread_state(current)[0]

    def begin_turn(self, thread, session, cwd, operation, spec, *, settings=None):
        try:
            require(
                self.verify(thread, session, cwd, settings=settings) == "idle",
                "thread_busy",
                "The selected native Thread is unavailable for new work.",
            )
        except WorkbenchError as error:
            error.before_native_turn = True
            raise
        execution = {"model": self.route["model"]}
        if settings is not None:
            execution["model"] = settings["model"]
            if settings["effort"] is not None:
                execution["effort"] = settings["effort"]
        result = self._call(
            "turn/start",
            {
                "threadId": thread,
                "cwd": cwd,
                "runtimeWorkspaceRoots": [cwd],
                **execution,
                "permissions": "wb-study",
                "approvalPolicy": "never",
                "clientUserMessageId": operation,
                "input": spec.native_input(),
            },
        )
        return {
            "thread": thread,
            "session": session,
            "turn": native_id(self._member(result, "turn", mutation=True)["id"]),
        }

    def loaded(self, thread):
        cursor = None
        for _ in range(20):
            page = self._call("thread/loaded/list", {"limit": 100, "cursor": cursor})
            require(
                type(page.get("data")) is list and len(page["data"]) <= 100,
                "managed_observation_unavailable",
                "Invalid loaded Thread readback.",
            )
            if thread in page["data"]:
                return True
            cursor = page.get("nextCursor")
            if cursor is None:
                return False
        raise WorkbenchError(
            "managed_observation_unavailable",
            "Loaded Thread inventory exceeds the observation window.",
        )

    def archived(self, thread, session, cwd):
        return self._listed(thread, session, cwd, archived=True)

    def _listed(self, thread, session, cwd, *, archived):
        page = self._call(
            "thread/list",
            {
                "includedThreadIds": [thread],
                "archived": archived,
                "limit": 2,
                "cwd": cwd,
                "modelProviders": [self.route["provider"]],
            },
        )
        rows = page.get("data")
        require(
            type(rows) is list and len(rows) <= 1 and not page.get("nextCursor"),
            "managed_observation_unavailable",
            "Archive observation unavailable.",
        )
        if rows:
            require(
                rows[0].get("id") == thread
                and rows[0].get("sessionId") == session
                and rows[0].get("cwd") == cwd,
                "managed_destination_changed",
                "Archived native identity differs.",
            )
        return bool(rows)
