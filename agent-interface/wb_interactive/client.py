"""Persistent asynchronous local adapter; only this code chooses worker commands."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import uuid

from .contracts import (OPERATIONS, RESULT_SCHEMA, TERMINAL, ProtocolError,
                        token, validate_task)
from .storage import (atomic_json, encoded, event, locked, no_links, now,
                      public_status, read_json, sha, task_directory)
from .storage import read_regular
from .adapters import normalize_resources, registrations


class LocalClient:
    """Operator-configured local task store and fixed worker adapter.

    No network transport, arbitrary command or automatic code execution exists.
    Workers outlive notebook calls; callers may reconnect to the same store.
    The store must not be shared with an adversarial process of the same UID.
    """
    def __init__(self, root, *, allowed_operations=(), start_workers=True, max_workers=2,
                 adapters=(), resources=None):
        self.registrations = registrations(adapters)
        self.resources = normalize_resources(resources)
        operations = frozenset(allowed_operations)
        if (not operations <= OPERATIONS | set(self.registrations) or type(start_workers) is not bool
                or type(max_workers) is not int or not 1 <= max_workers <= 8):
            raise ProtocolError("invalid_configuration", "Unknown operator capability or worker setting.")
        self.root = no_links(Path(root).expanduser().absolute())
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.root.is_dir():
            raise ProtocolError("unsafe_path", "The selected task store must be a directory.")
        self.allowed_operations = operations
        self.start_workers = start_workers
        self.max_workers = max_workers
        self._processes = {}

    def capabilities(self):
        """Return safe manifests; operator import targets and resource paths stay private."""
        items = [{"operation": name, "status": "available" if name in self.allowed_operations else "disabled",
                  "result_kind": "synthetic-integral" if name == "integrate_decay" else "inert-plot-recipe"}
                 for name in sorted(OPERATIONS)]
        for name, entry in sorted(self.registrations.items()):
            manifest = entry["manifest"]
            configured = all(any(resource["kind"] == item["kind"]
                                 and set(item["files"]) <= set(resource["files"])
                                 for resource in self.resources.values())
                             for item in manifest["resources"].values())
            status = ("disabled" if name not in self.allowed_operations
                      else "available" if configured else "unconfigured")
            items.append({**manifest, "status": status})
        return items

    def _check_capacity(self):
        active = 0
        for child in self.root.iterdir():
            if not child.name.startswith("t-"):
                continue
            directory = task_directory(self.root, child.name)
            state = read_json(directory / "state.json")
            active += bool(state.get("worker_launched") and state["state"] not in TERMINAL)
        if active >= self.max_workers:
            raise ProtocolError("capacity_exceeded", "The operator's active-worker limit has been reached.")

    def submit(self, specification):
        # A request cannot enlarge the operator-owned capability set.
        spec = validate_task(specification, self.allowed_operations,
                             adapter_entries=self.registrations, resources=self.resources)
        operator = {"adapters": self.registrations, "resources": self.resources,
                    "allowed_operations": sorted(self.allowed_operations)}
        with locked(self.root):
            if self.start_workers:
                self._check_capacity()
            task_id = "t-" + uuid.uuid4().hex
            directory = self.root / task_id
            directory.mkdir(mode=0o700)
            created = now()
            state = {"task_id": task_id, "state": "queued", "progress": 0.0,
                     "created_at": created, "updated_at": created,
                     "request_sha256": sha(encoded(spec)),
                     "operator_sha256": sha(encoded(operator)), "logs": []}
            event(state, "task_submitted")
            atomic_json(directory / "request.json", spec)
            atomic_json(directory / "operator.json", operator)
            atomic_json(directory / "state.json", state)
        if self.start_workers:
            try:
                self.start(task_id)
            except ProtocolError as error:
                if error.code != "capacity_exceeded":
                    raise
                # Another client may have filled capacity after the first
                # check. Preserve the known ID and queued state for retry.
                pass
        return task_id

    def start(self, task_id):
        """Start a queued task using the fixed local worker, useful for adapters."""
        directory = task_directory(self.root, task_id)
        with locked(self.root), locked(directory):
            state = read_json(directory / "state.json")
            if state["state"] != "queued" or state.get("worker_launched"):
                raise ProtocolError("invalid_state", "Only an unstarted queued task can be started.")
            self._check_capacity()
            # Re-check this client's operator capability before launching.
            spec = read_json(directory / "request.json")
            validate_task(spec, self.allowed_operations, adapter_entries=self.registrations,
                          resources=self.resources)
            state["worker_launched"] = True
            event(state, "worker_launch_requested")
            atomic_json(directory / "state.json", state)
            try:
                process = subprocess.Popen(
                    [sys.executable, "-I", "-B", str(Path(__file__).with_name("_worker.py")), str(directory)],
                    cwd=directory, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True,
                    env={"PATH": os.defpath, "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"})
            except OSError:
                state["state"] = "failed"
                state["error"] = {"code": "worker_launch_failed", "message": "The fixed worker could not be launched."}
                event(state, "worker_launch_failed")
                atomic_json(directory / "state.json", state)
            else:
                self._processes[task_id] = process
        return self.status(task_id)

    def status(self, task_id):
        directory = task_directory(self.root, task_id)
        process = self._processes.get(task_id)
        if process is not None and process.poll() is not None:
            with locked(directory):
                state = read_json(directory / "state.json")
                if state["state"] not in TERMINAL:
                    state["state"] = "failed"
                    state["error"] = {"code": "worker_stopped", "message": "The worker stopped without a terminal result."}
                    event(state, "worker_stopped")
                    atomic_json(directory / "state.json", state)
            del self._processes[task_id]
        return public_status(read_json(directory / "state.json"))

    def result(self, task_id):
        status = self.status(task_id)
        if status["state"] not in TERMINAL:
            raise ProtocolError("not_ready", "The task has not reached a terminal state.")
        directory = task_directory(self.root, task_id)
        state = read_json(directory / "state.json")
        if state["state"] == "succeeded":
            record = read_json(directory / "result.json")
            return {**record, "logs": state["logs"]}
        return {"schema": RESULT_SCHEMA, "task_id": task_id, "state": state["state"],
                "result": None, "artifacts": [], "error": state.get("error"),
                "provenance": {"request_sha256": state["request_sha256"]}, "logs": state["logs"]}

    def cancel(self, task_id):
        directory = task_directory(self.root, task_id)
        with locked(directory):
            state = read_json(directory / "state.json")
            if state["state"] in TERMINAL:
                return public_status(state)
            if state["state"] == "cancelling":
                return public_status(state)
            if not state.get("worker_launched"):
                state["state"] = "cancelled"
                event(state, "cancelled_before_start")
            else:
                state["state"] = "cancelling"
                event(state, "cancellation_requested")
            atomic_json(directory / "state.json", state)
        return self.status(task_id)

    def artifact(self, task_id, artifact_id):
        token(artifact_id)
        result = self.result(task_id)
        matches = [item for item in result["artifacts"] if item["id"] == artifact_id]
        if len(matches) != 1:
            raise ProtocolError("unknown_artifact", "The result does not contain this artifact ID.")
        descriptor = matches[0]
        path = no_links(task_directory(self.root, task_id) / ("artifact-" + artifact_id))
        data = read_regular(path, 1_048_576, unavailable="artifact_unavailable")
        if len(data) != descriptor["bytes"] or sha(data) != descriptor["sha256"]:
            raise ProtocolError("artifact_integrity_error", "The artifact differs from its recorded bytes.")
        return data
