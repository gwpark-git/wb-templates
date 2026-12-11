"""Run authorized visiting individuals within the requesting Thread's Profile."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, closing, ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sqlite3
import re
import sys
import threading
import time
import uuid

from ._files import no_links, read_regular
from ._visit_native import VisitNative
from ._visit_tools import VisitTools
from .visit_knowledge import VisitKnowledge
from ._websocket import MAX_MESSAGE
from .contracts import encoded, fields, native_id, profile_name, text
from .errors import WorkbenchError, require
from .managed import _affiliation_module
from .profiles import pinned_module

ACTIONS = ("discover", "invite", "ask", "status", "return", "recall", "reassign", "propose", "review", "proposals", "cancel")


def _digest(obj):
    return hashlib.sha256(encoded(obj)).hexdigest()


def _load_pin(pin, name):
    return pinned_module(pin["path"], pin["sha256"], name)


def _members(values):
    require(isinstance(values, list) and values and all(isinstance(i, str) for i in values)
            and len(set(values)) == len(values), "invalid_contract", "Select distinct visiting individuals.")
    return values


def _child_operation(operation, individual):
    return str(uuid.uuid5(uuid.UUID(operation), individual))


def _summary(row):
    return {k: row[k] for k in ("visit", "group", "host", "source", "individual", "state")}


def _run_summary(run):
    return {k: run[k] for k in ("operation", "state", "result", "worker") if k in run}


def _projection(packet):
    layers = ("source_background", "host_context", "reviewed_methods", "adopted_checkpoint")
    return {"layers": {key: _digest(packet[key]) for key in layers if key in packet},
            "experiences": [entry["digest"] for entry in packet["prior_experiences"]]}


def _continue_packet(packet, projected, previous):
    if not previous:
        return
    old = previous["request"].get("projection")
    if old is None:
        return
    reused = [key for key, digest in projected["layers"].items() if old["layers"].get(key) == digest]
    known = set(old["experiences"])
    for key in reused:
        del packet[key]
    packet["prior_experiences"] = [e for e in packet["prior_experiences"] if e["digest"] not in known]
    packet["continuation"] = {"turn": previous["result"]["turn"], "retained_layers": reused}


def _error(err):
    if isinstance(err, WorkbenchError):
        return err.as_dict()
    if isinstance(err, PermissionError):
        return {"code": "visit_unavailable", "message": "Current Profile or source release does not admit this operation."}
    if isinstance(err, KeyError):
        return {"code": "visit_not_found", "message": "No matching operation is available to this Thread."}
    return {"code": "visit_refused", "message": "Check the selected configuration, operation and original visit state."}


class VisitRuntime:
    """Trusted broker/CLI adapter. Binding and principal overrides are server-side only."""

    def __init__(self, config_path):
        self.path = no_links(config_path)
        info = self.path.stat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o077,
                "unsafe_policy", "Use an operator-private runtime policy.")
        self.policy_bytes = read_regular(self.path)
        self.config = json.loads(self.policy_bytes)
        cfg = self.config
        require(cfg.get("schema") == "wb.agent-visits.runtime.v1", "invalid_policy", "Unsupported visit runtime policy.")
        self.session = _load_pin(cfg["session_helper"], "_wb_visit_session")
        self.bindings = _load_pin(cfg["binding_helper"], "_wb_visit_binding")
        self.affiliation = _affiliation_module(cfg["affiliation_helper"])
        self.owner = _load_pin(cfg["visit_helper"], "_wb_visit_owner")
        self.native = VisitNative
        self.native_route = dict(cfg["native"])
        if "native_tool_bundle" in cfg:
            self.native_route["tool_bundle"] = cfg["native_tool_bundle"]

    def execute(self, action, data, *, binding=None, principal=None):
        require(action in ACTIONS and type(data) is dict, "unsupported_operation", "Unknown visit action or payload.")
        selected = principal if principal is not None else self.config["principal"]
        call = _Invocation(self, selected, binding)
        with call.live_binding() as origin:
            call.identify(origin)
        data = dict(data)
        call.notebook_origin = data.pop("notebook", None)
        if call.notebook_config() is not None:
            fields(call.notebook_origin, ("path", "revision"))
            call.notebook_policy()
        else:
            require(call.notebook_origin is None, "notebook_origin", "No rule-aware visit route is configured.")
        return call.return_(data) if action == "return" else getattr(call, action)(data)


class _Invocation(VisitKnowledge):
    def __init__(self, runtime, principal, origin):
        self.runtime = runtime
        self.cfg = runtime.config
        self.principal = principal
        self.origin = origin
        self.local = threading.local()

    @contextmanager
    def live_binding(self):
        # The Session helper owns the lock. A group or exact replay can nest its own checks.
        active = getattr(self.local, "binding", None)
        if active is not None:
            yield active
            return
        info = self.runtime.path.stat()
        if info.st_uid not in (0, os.geteuid()) or info.st_mode & 0o077 or read_regular(self.runtime.path) != self.runtime.policy_bytes:
            raise PermissionError("Runtime policy changed")
        with self.runtime.bindings.binding(self.cfg["workspace"], principal=self.principal, origin=self.origin,
                                           session_owner=self.runtime.session) as actual:
            self.local.binding = actual
            try:
                yield actual
            finally:
                self.local.binding = None

    def identify(self, actual):
        self.origin_pin = dict(actual, principal=self.principal)
        self.host = actual["host"]
        self.thread = actual["thread"]
        require(self.host in self.cfg["hosts"], "visit_unavailable", "Current Profile has no local visit route.")
        self.host_cfg = self.cfg["hosts"][self.host]
        self.work_root = no_links(self.cfg["work_roots"][self.host])
        roots = {}
        for role, name in (("episode_root", "episode_roots"), ("account_root", "account_roots")):
            if name in self.cfg:
                roots[role] = self.cfg[name].__getitem__
        self.store = self.runtime.owner.VisitStore(self.cfg["state_root"], self.authorize, **roots)

    @contextmanager
    def current(self):
        with self.live_binding() as current:
            if dict(current, principal=self.principal) != self.origin_pin:
                raise PermissionError("Calling Thread changed")
            yield

    @contextmanager
    def release(self, source, individual, provider, action, *, origin_host=None):
        if individual not in self.host_cfg["sources"].get(source, []):
            raise PermissionError("Unlisted source individual")
        if origin_host not in (None, self.host):
            permitted = self.host_cfg.get("cross_host_experience", {}).get(source, [])
            if type(permitted) is not list or origin_host not in permitted:
                raise PermissionError("Host has not admitted this origin for experience retrieval")
        with self._source_guard(self.host, source, individual, provider, action, origin_host) as packet:
            yield packet

    @contextmanager
    def _source_guard(self, host, source, individual, provider, action, origin_host=None):
        with ExitStack() as stack:
            try:
                packet = stack.enter_context(self.runtime.affiliation.released_visit(self.cfg["release_policy"],
                        host=host, source=source, individual=individual, provider=provider, action=action,
                        origin_host=origin_host))
            except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
                raise PermissionError("Source release unavailable") from None
            yield packet

    @contextmanager
    def authorize(self, action, scope):
        source, individual = scope["source"], scope["individual"]
        with self.current():
            if action in ("accounts", "recall") and scope.get("reader_host") is None:
                if self.host != source:
                    raise PermissionError("Recall requires the source Profile")
                with self._source_guard(scope["host"], source, individual, self.host_cfg["settings"]["provider"], "recall"):
                    yield
                return
            if action in ("recall", "cross-host-reuse"):
                if self.host != scope["reader_host"]:
                    raise PermissionError("Episode history belongs to another host")
                with self.release(source, individual, self.local.reader_provider, "experience-reuse", origin_host=scope["host"]):
                    yield
                return
            if action == "reassign":
                grant = self.cfg.get("reassignments", {}).get(scope["operation"])
                required = ("host", "visit", "source", "individual", "expected_origin", "new_origin",
                            "expected_generation", "checkpoint")
                if grant != {k: scope[k] for k in required} or self.host != scope["host"] or self.origin_pin != scope["new_origin"]:
                    raise PermissionError("An exact host reassignment decision is required")
                background = scope["background"]
                settings = self._settings(background["settings"])
                with self._available(source, individual, settings["provider"]) as current:
                    if _digest(current) != background["release_digest"] or background["host_edition"] != self._host_edition():
                        raise PermissionError("The host or source edition changed")
                    yield
                return
            if scope["host"] != self.host or scope["thread"] != self.thread:
                raise PermissionError("Wrong originating Thread")
            background = scope["background"]
            if background["origin"] != self.origin_pin:
                raise PermissionError("Visit belongs to another activation")
            retained = background.get("notebook_scope")
            config = self.notebook_policy()
            if retained is not None and (config is None or config["id"] != retained["notebook"]):
                raise PermissionError("This visit belongs to another notebook")
            if config is not None and retained is None:
                raise PermissionError("This visit has no authorized notebook origin")
            if action == "refresh-notebook":
                notebook = self.notebook(source, individual, background["settings"])
                if (notebook is None or self.notebook_scope(notebook) != scope.get("notebook_scope")
                        or scope["expected_origin"] != self.origin_pin or scope["new_origin"] != self.origin_pin):
                    raise PermissionError("The notebook refresh belongs to another origin or revision")
            if background.get("notebook_scope") and action in ("lookup", "tool", "dispatch", "bind-worker"):
                retained = background["notebook_scope"]
                notebook = self.notebook(source, individual, background["settings"], current=True)
                if (notebook is None or notebook.identity != retained["notebook"] or
                        not all(pair in [[r["id"], r["edition"]] for r in notebook.inventory]
                                for pair in retained["documents"])):
                    raise PermissionError("The original notebook release is unavailable")
            if action in ("return", "finish"):
                # Seal the host visit even when source writes must be deferred.
                yield
                return
            if action not in ("episode-write", "account-write"):
                self._settings(background["settings"])
                if background["host_edition"] != self._host_edition():
                    raise PermissionError("The host context or native route edition changed")
            mode = action if action in ("episode-write", "account-write") else "visit"
            with self.release(source, individual, background["settings"]["provider"], mode) as fresh:
                if mode == "visit" and _digest(fresh) != background["release_digest"]:
                    raise PermissionError("The original source edition or membership changed")
                if action == "invite":
                    with self.release(source, individual, background["settings"]["provider"], "episode-write"), \
                         self.release(source, individual, background["settings"]["provider"], "account-write"):
                        yield
                elif action in ("lookup", "tool", "bind-worker", "dispatch"):
                    directory = self._work_dir(scope["visit"], background)
                    if action == "tool" and self._cancel_path(directory, scope["operation"]).exists():
                        raise PermissionError("This worker operation was cancelled")
                    self._reviewed_history(scope, background["settings"]["provider"], directory)
                    with self._experience_guards(source, individual, background["settings"]["provider"], directory, []):
                        yield
                else:
                    yield

    def _reviewed_history(self, scope, provider, directory, *, incoming=None):
        marker = no_links(directory / ".reviewed-methods.sha256")
        if not marker.exists() and incoming is None:
            return
        current = _digest(self.reviewed_visit_methods(scope, provider))
        if marker.exists():
            if read_regular(marker, 64).decode() != current:
                raise PermissionError("The reviewed source selection changed for this history")
        if incoming is not None:
            if _digest(incoming) != current:
                raise PermissionError("The reviewed source selection changed before sending")
            if incoming and not marker.exists():
                with marker.open("xb") as f:
                    f.write(current.encode())
                    f.flush()
                    os.fsync(f.fileno())

    def _work_dir(self, visit, background):
        generation = background.get("generation", 1)
        require(type(generation) is int and generation >= 1, "visit_worker_mismatch", "Invalid visit generation.")
        name = native_id(visit) + (".g" + str(generation) if generation > 1 else "")
        return no_links(self.work_root / name)

    @contextmanager
    def _experience_guards(self, source, individual, provider, directory, entries, *, remember=False):
        # Each immutable marker represents a disclosure already present in native history.
        # It contains only the origin Profile name, never researcher content.
        root = no_links(directory / ".experience-origins")
        if remember:
            root.mkdir(mode=0o700, exist_ok=True)
        previous = {profile_name(v.name) for v in root.iterdir()} if root.exists() else set()
        origins = previous | {profile_name(e["host"]) for e in entries}
        with ExitStack() as grants:
            for origin in sorted(origins):
                grants.enter_context(self.release(source, individual, provider, "experience-reuse", origin_host=origin))
            if remember:
                for origin in sorted(origins - previous):
                    no_links(root / origin).touch(mode=0o600, exist_ok=False)
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            yield

    @contextmanager
    def _available(self, source, individual, provider):
        with self.release(source, individual, provider, "visit") as packet, \
             self.release(source, individual, provider, "episode-write"), \
             self.release(source, individual, provider, "account-write"):
            yield packet

    def _settings(self, incoming):
        base = self.host_cfg["settings"]
        if incoming is not None:
            fields(incoming, (), ("model", "provider", "effort"))
        wanted = {**base, **(incoming or {})}
        require(wanted in self.host_cfg["allowed_settings"], "unsupported_setting",
                "Select a model, provider and reasoning effort admitted by the host.")
        return wanted

    def discover(self, data):
        fields(data, ())
        agents = []
        settings = self._settings(None)
        with self.current():
            for source, individuals in self.host_cfg["sources"].items():
                for individual in individuals:
                    try:
                        with self._available(source, individual, settings["provider"]) as packet:
                            agents.append(dict(source=source, individual=individual,
                                               topic=packet.get("topic"), foundation=packet.get("foundation", {}).get("name")))
                    except PermissionError:
                        continue
        return dict(agents=agents, visits=self.status({})["visits"], settings=settings,
                    allowed_settings=self.host_cfg["allowed_settings"], tools=self.host_cfg.get("tools", []))

    def notebook_config(self):
        if self.origin is None:
            return None
        return self.host_cfg.get("notebook_rules", {}).get(self.origin.get("endpoint"))

    def notebook_policy(self):
        from .notebook_rules import select_policy
        config = self.notebook_config()
        return select_policy(config, path=self.notebook_origin["path"]) if config is not None else None

    def notebook(self, source, individual, settings, *, current=False):
        policy = self.notebook_policy()
        if policy is None:
            return None
        from .notebook_rules import NotebookRules
        root, cfg = self.runtime.session.configuration(self.cfg["workspace"])
        def permitted(path):
            self.runtime.session.local(root, str(path.relative_to(root)), cfg)
        return NotebookRules(policy, None if current else self.notebook_origin, profile=self.host, recipient=source + "/" + individual,
                             model=settings["model"], provider=settings["provider"], check_path=permitted)

    @staticmethod
    def notebook_scope(notebook):
        return {"notebook": notebook.identity, "edition": _digest(notebook.packet(eager=False)),
                "documents": [[r["id"], r["edition"]] for r in notebook.inventory]}

    def _host_edition(self):
        return _digest([self.host_cfg["context"], self.cfg["native"], self.host_cfg.get("tools", [])])

    def _host_context(self, provider):
        root, cfg = self.runtime.session.configuration(self.cfg["workspace"])
        require(str(root) == self.cfg["workspace"], "workspace_mismatch", "Use the configured Session workspace.")
        result = []
        for record in self.host_cfg["context"]:
            providers = record.get("providers", [self.host_cfg["settings"]["provider"]])
            require(type(providers) is list and provider in providers, "visit_host_context_denied",
                    "The host context release does not cover this provider.")
            path = Path(record["path"])
            relative = path.relative_to(root) if path.is_absolute() else path
            admitted = self.runtime.session.local(root, str(relative), cfg, exists=True)
            require(no_links(root / relative) == admitted, "unsafe_path", "Choose a direct host context source.")
            raw = read_regular(admitted, MAX_MESSAGE)
            require(hashlib.sha256(raw).hexdigest() == record["sha256"], "visit_host_context_changed",
                    "An approved host source has changed.")
            result.append({"name": record.get("name", Path(record["path"]).name), "text": raw.decode(),
                           "sha256": record["sha256"]})
        return result

    def invite(self, data):
        fields(data, ("operation", "source", "individuals", "question"), ("context", "settings"))
        operation = native_id(data["operation"])
        source, people = profile_name(data["source"]), _members(data["individuals"])
        settings = self._settings(data.get("settings"))
        question = text(data["question"], 1_048_576)
        context = text(data.get("context", ""), 4_194_304, empty=True)
        request_digest = _digest(data if self.notebook_policy() is None else [data, self.notebook_origin])
        admissions = {}
        if self.notebook_policy() is not None:
            for person in people:
                try:
                    admissions[person] = self.notebook_scope(self.notebook(source, person, settings))
                except WorkbenchError as error:
                    raise WorkbenchError("notebook_preflight", f"{source}/{person}: {error.message}") from error
        try:
            group = self.store.lookup_group(self.host, self.thread, operation)
            require(all(r["background"]["invite_digest"] == request_digest for r in group["visits"]),
                    "visit_conflict", "This invitation already has a different request.")
        except KeyError:
            members = []
            for person in people:
                try:
                    with self.current(), self._available(source, person, settings["provider"]) as released:
                        background = dict(origin=self.origin_pin, release_digest=_digest(released),
                                          settings=settings, invite_digest=request_digest, host_edition=self._host_edition())
                        if person in admissions:
                            background["notebook_scope"] = admissions[person]
                        members.append(dict(individual=person, background=background))
                except PermissionError:
                    continue
            require(not admissions or len(members) == len(people), "visit_unavailable",
                    "Choose the eligible participants before dispatching the notebook request.")
            require(members, "visit_unavailable", "No selected source individual is available.")
            group = self.store.invite(self.host, self.thread, source, operation, members, question)
        present = {row["individual"] for row in group["visits"]}
        errors = [dict(individual=p, state="refused", error=_error(PermissionError())) for p in people if p not in present]

        def execute_member(row):
            child = _child_operation(operation, row["individual"])
            try:
                run = self._run(row, child, question, context)
                return {**_summary(row), "operation": child, "run": _run_summary(run)}
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                return {**_summary(row), "operation": child, "error": _error(exc)}
        slots = self.host_cfg.get("concurrency", 1)
        require(type(slots) is int and slots > 0, "invalid_policy", "Configure positive execution slots.")
        with ThreadPoolExecutor(max_workers=min(slots, max(1, len(group["visits"])))) as pool:
            visits = list(pool.map(execute_member, group["visits"]))
        return {"group": group["group"], "visits": visits + errors}

    @contextmanager
    def _worker_lock(self, directory, *, blocking=True):
        directory.mkdir(mode=0o700, exist_ok=True)
        require(directory.stat().st_uid == os.geteuid() and not directory.stat().st_mode & 0o077,
                "visit_work_root", "An operator-private visit work area is required.")
        descriptor = os.open(directory / ".worker.lock", os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError:
                yield None
                return
            yield directory
        finally:
            os.close(descriptor)

    def _previous_turn(self, row):
        if row["worker"] is None:
            return None
        args = (self.host, self.thread, row["visit"])
        last = self.store.latest_operation(*args)
        if last is None:
            return None
        run = self.store.lookup(*args, last)
        if run["state"] != "completed" or run["worker"] != row["worker"]:
            return None
        native = run["result"]
        if native.get("worker") != row["worker"] or native.get("disposition") != "completed":
            return None
        digest = hashlib.sha256(run["request"]["input"].encode()).hexdigest()
        return run if native.get("native_input_sha256") == digest else None

    @staticmethod
    def _cancel_path(directory, operation):
        return no_links(directory / (".cancel-" + native_id(operation)))

    def cancel(self, data):
        fields(data, ("visit", "operation"))
        visit, op = native_id(data["visit"]), native_id(data["operation"])
        args = (self.host, self.thread, visit)
        row = self.store.get(*args)
        run = self.store.lookup(*args, op)
        if run["state"] in ("completed", "failed"):
            return {"visit": visit, "run": _run_summary(run)}
        directory = self._work_dir(visit, row["background"])
        with self.authorize("finish", row):
            marker = self._cancel_path(directory, op)
            marker.touch(mode=0o600, exist_ok=True)
        return {"visit": visit, "operation": op, "state": "cancel_requested"}

    def _refresh_allowed(self, args, row, scope):
        if row["background"].get("notebook_scope", {}).get("notebook") != scope["notebook"]:
            raise PermissionError("Open a new visit for this notebook")
        require(not self.store.has_operation(*args), "visit_conflict",
                "Read the original operation before sending a different revision.")

    def _run(self, row, operation, question, context):
        visit = row["visit"]
        args = (self.host, self.thread, visit, operation)
        spec = {"question": question, "thread_context": context}
        notebook = self.notebook(row["source"], row["individual"], row["background"]["settings"])
        if notebook is not None:
            packet_rules = notebook.packet(eager=False)
            scope = self.notebook_scope(notebook)
            spec["notebook_scope"] = scope
            if row["background"].get("notebook_scope") != scope:
                self._refresh_allowed(args, row, scope)
                row = self.store.reassign(self.host, self.thread, visit,
                    str(uuid.uuid5(uuid.UUID(operation), "refresh-notebook")),
                    expected_origin=self.origin_pin, new_origin=self.origin_pin,
                    checkpoint="Use the current notebook and supplied task context.",
                    expected_generation=row["background"].get("generation", 1), notebook_scope=scope)
        else:
            require("notebook_scope" not in row["background"], "notebook_origin",
                    "Resume the visit through its original notebook.")
        with self._worker_lock(self._work_dir(visit, row["background"])) as cwd:
            try:
                run = self.store.lookup(*args)
                require(run["request"]["spec"] == spec, "visit_conflict", "Original turn has different content.")
                if run["state"] in ("completed", "failed"):
                    return run
                prompt = run["request"]["input"]
                projection = run["request"].get("projection") or _projection(json.loads(prompt))
            except KeyError:
                settings = row["background"]["settings"]
                self.local.reader_provider = settings["provider"]
                experiences = self.store.recall(row["source"], row["individual"], host=self.host)
                previous = self._previous_turn(row)
                with self.current(), self.release(row["source"], row["individual"], settings["provider"], "visit") as source:
                    require(_digest(source) == row["background"]["release_digest"],
                            "visit_source_changed", "Source release has changed.")
                    packet = {"schema": "wb.visiting-turn.v1", "individual": row["individual"],
                              "source_profile": row["source"], "source_background": source,
                              "prior_experiences": experiences, "execution_profile": self.host,
                              "host_context": self._host_context(settings["provider"]), "requesting_thread": self.thread, **spec}
                    if notebook is not None:
                        packet["notebook_rules"] = packet_rules
                    packet["reviewed_methods"] = self.reviewed_visit_methods(row, settings["provider"])
                    if row["background"].get("checkpoint"):
                        packet["adopted_checkpoint"] = row["background"]["checkpoint"]
                    projection = _projection(packet)
                    _continue_packet(packet, projection, previous)
                    prompt = encoded(packet).decode()
                run = self.store.begin(*args, {"spec": spec, "input": prompt, "projection": projection})
            if run["state"] == "dispatching":
                return self._recover(row, run, producer=True)
            settings = row["background"]["settings"]
            with ExitStack() as stack:
                dispatched = False
                try:
                    native = stack.enter_context(closing(self.runtime.native(self.runtime.native_route, cwd)))
                    native.tools = VisitTools(self.host_cfg.get("tools", []), cwd, lambda: self.store.tool_effect(*args))
                    if notebook is not None:
                        native.tools.notebook = notebook
                    bound = self.store.bind_worker_factory(*args, lambda previous: native.open(settings, previous))
                    worker = bound["worker"]

                    def send():
                        nonlocal dispatched
                        packet = json.loads(prompt)
                        if self._cancel_path(cwd, operation).exists():
                            raise WorkbenchError("visit_cancelled_before_dispatch", "The host cancelled this original operation.")
                        if notebook is not None:
                            fresh = self.notebook(row["source"], row["individual"], settings)
                            require(self.notebook_scope(fresh) == scope, "notebook_changed",
                                    "The notebook changed before dispatch.")
                        reviewed = self.reviewed_visit_methods(row, settings["provider"])
                        require(_digest(reviewed) == projection["layers"].get("reviewed_methods", _digest([])),
                                "visit_source_changed", "The approved source methods changed before submission.")
                        self._reviewed_history(row, settings["provider"], cwd, incoming=reviewed)
                        # The receiver entries are immutable. Recheck the separate recall audience
                        # immediately before they can become model-facing in this native history.
                        with self._experience_guards(row["source"], row["individual"], settings["provider"], cwd,
                                                     packet["prior_experiences"], remember=True):
                            require(projection["layers"]["host_context"] == _digest(self._host_context(settings["provider"])),
                                    "visit_host_context_changed", "Host evidence changed before submission.")
                            native.check_send(worker, operation, prompt)
                            dispatched = True
                            return native.send(worker, operation, prompt)

                    accepted = self.store.dispatch(*args, send)
                except (ValueError, KeyError, OSError, RuntimeError) as exc:
                    if not dispatched or isinstance(exc, WorkbenchError) and exc.code == "native_rejected":
                        self.store.finish(*args, {"reason": _error(exc)["code"]}, failed=True)
                    raise
                deadline = time.monotonic() + self.host_cfg.get("wait_seconds", 600)
                interrupted = False
                while True:
                    outcome = native.result(worker, operation, prompt, turn_id=accepted)
                    if outcome:
                        return self.store.finish(*args, outcome, failed=outcome["disposition"] != "completed")
                    if not interrupted and self._cancel_path(cwd, operation).exists():
                        interrupted = True
                        try:
                            native.interrupt(worker, accepted)
                        except WorkbenchError as error:
                            # Completion can win immediately before the interrupt. Read the actual disposition.
                            if error.code != "native_rejected":
                                raise
                    if time.monotonic() >= deadline:
                        raise WorkbenchError("visit_settlement_pending", "Lookup this original operation to reconcile its disposition.")
                    time.sleep(0.25)

    def _recover(self, row, run, *, producer=False):
        if run["state"] != "dispatching" or not run["worker"]:
            return run
        worker = run["worker"]
        cwd = no_links(worker["cwd"])
        visit = native_id(row["visit"])
        require(cwd.parent == self.work_root and re.fullmatch(re.escape(visit) + r"(?:\.g[1-9][0-9]*)?", cwd.name), "visit_worker_mismatch", "The visit work root has changed.")
        # A detached reader of a live rollout may interpret its unfinished Turn as interrupted.
        # Only the owning producer or a reconciler after producer exit may settle that record.
        with ExitStack() as stack:
            if not producer and stack.enter_context(self._worker_lock(cwd, blocking=False)) is None:
                return run
            native = stack.enter_context(closing(self.runtime.native(self.runtime.native_route, cwd)))
            outcome = native.result(worker, run["operation"], run["request"]["input"] if "request" in run else None,
                                    input_sha256=run.get("input_sha256"))
            if outcome:
                return self.store.finish(self.host, self.thread, row["visit"], run["operation"],
                                         outcome, failed=outcome["disposition"] != "completed")
            return run

    def ask(self, data):
        fields(data, ("visit", "operation", "question"), ("context",))
        visit = native_id(data["visit"])
        row = self.store.get(self.host, self.thread, visit)
        run = self._run(row, native_id(data["operation"]), text(data["question"], 1048576),
                        text(data.get("context", ""), 4194304, empty=True))
        return {"visit": visit, "operation": data["operation"], "run": _run_summary(run)}

    def status(self, data):
        fields(data, (), ("visit", "operation"))
        if "visit" in data:
            visit = native_id(data["visit"])
            try:
                row = self.store.get(self.host, self.thread, visit)
                if "operation" in data:
                    run = self.store.lookup(self.host, self.thread, visit, native_id(data["operation"]))
                    return {**_summary(row), "run": _run_summary(self._recover(row, run))}
                return {**_summary(row), "latest_operation": self.store.latest_operation(self.host, self.thread, visit)}
            except PermissionError:
                safe = self.store.return_status(self.host, self.thread, visit)
                if "operation" in data:
                    op = native_id(data["operation"])
                    pending = self.store.lookup(self.host, self.thread, visit, op, settlement=True)
                    settled = self._recover({"visit": visit}, pending)
                    safe["run"] = {"operation": op, "state": settled["state"]}
                return safe
        if "operation" in data:
            operation = native_id(data["operation"])
            group = self.store.lookup_group(self.host, self.thread, operation)
            visits = []
            for row in group["visits"]:
                child = _child_operation(operation, row["individual"])
                try:
                    entry = self.status({"visit": row["visit"], "operation": child})
                except KeyError:
                    entry = _summary(row)
                visits.append(entry)
            return {"group": group["group"], "visits": visits}
        return {"visits": [_summary(v) for v in self.store.list_visits(self.host, self.thread)]}

    def recall(self, data):
        fields(data, (), ("individual",))
        if "individual" in data:
            return {"episodes": self.store.recall(self.host, text(data["individual"], 128))}
        return {"accounts": self.store.accounts(self.host)}

    def reassign(self, data):
        fields(data, ("operation", "visit"))
        operation, visit = native_id(data["operation"]), native_id(data["visit"])
        grant = self.cfg.get("reassignments", {}).get(operation)
        if not isinstance(grant, dict) or grant.get("visit") != visit or grant.get("new_origin") != self.origin_pin:
            raise PermissionError("The host has not issued this adoption decision")
        view = self.store.reassign(self.host, self.thread, visit, operation, expected_origin=grant["expected_origin"],
                                   new_origin=self.origin_pin, expected_generation=grant["expected_generation"],
                                   checkpoint=text(grant["checkpoint"], 1_048_576))
        return {**_summary(view), "generation": view["background"]["generation"], "operation": operation}

    def return_(self, data):
        fields(data, ("operation", "visits", "accounts"))
        operation = native_id(data["operation"])
        visits = _members(data["visits"])
        require(type(data["accounts"]) is dict and set(data["accounts"]) == set(visits),
                "invalid_contract", "Supply an experience and source account for each chosen visit.")
        result = []
        for visit in visits:
            native_id(visit)
            account = data["accounts"][visit]
            fields(account, ("experience", "context"), ("experience_hosts",))
            audience = account.get("experience_hosts")
            if audience is not None:
                require(isinstance(audience, list) and all(profile_name(h) and h in self.cfg["hosts"] for h in audience),
                        "invalid_contract", "Choose commissioned Profile names for future experience reuse.")
            episode = text(account["experience"], 1048576)
            narrative = text(account["context"], 1048576)
            try:
                args = (self.host, self.thread, visit, operation, episode, narrative)
                receipt = self.store.return_visit(*args, experience_hosts=audience)
                if receipt.get("pending") == "turn":
                    run = self.store.lookup(self.host, self.thread, visit, receipt["operation"], settlement=True)
                    if self._recover({"visit": visit}, run)["state"] in ("completed", "failed"):
                        receipt = self.store.return_visit(*args, experience_hosts=audience)
                result.append(receipt)
            except (ValueError, KeyError, OSError) as exc:
                result.append(dict(visit=visit, state="unavailable", error=_error(exc)))
        return {"visits": result}


def default_policy(directory=None):
    if os.environ.get("WB_AGENT_VISIT_CONFIG"):
        return os.environ["WB_AGENT_VISIT_CONFIG"]
    root = Path(directory or Path.cwd()).absolute()
    for candidate in (root, *root.parents):
        policy = candidate / ".codex/agent-visits.json"
        if policy.exists() or policy.is_symlink():
            return str(policy)
    return str(root / ".codex/agent-visits.json")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=default_policy())
    parser.add_argument("action", choices=ACTIONS)
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(4_194_305) if not sys.stdin.isatty() else b""
        require(len(raw) <= 4_194_304, "visit_frame_limit", "Visit request exceeds the transport frame.")
        data = json.loads(raw) if raw.strip() else {}
        result = VisitRuntime(args.config).execute(args.action, data)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, OSError, RuntimeError) as e:
        print(json.dumps({"error": _error(e)}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
