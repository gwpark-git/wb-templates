"""Small application API over existing authorities; no scheduler or agent manager."""
from __future__ import annotations

from contextlib import nullcontext
import time
import uuid

from .contracts import (MAX_RESULT_BYTES, RequestReference, SessionReference, build_request,
                        encoded, main_origin, native_id, resolve_session_reference)
from .errors import WorkbenchError, require
from .receipts import ReceiptLog
from ._native import NativeClient

OPERATIONS = frozenset({"read", "resume", "submit", "start", "create"})
TERMINAL = frozenset({"completed", "interrupted", "failed"})
ACTIVE_FLAGS = frozenset({"waitingOnApproval", "waitingOnUserInput"})
_CURRENT_ATTACHMENT = object()


def thread_state(native):
    require(type(native) is dict and type(native.get("status")) is dict,
            "invalid_native_response", "Native Thread status must be structured metadata.")
    status = native["status"]
    kind = status.get("type")
    require(kind in {"idle", "notLoaded", "systemError", "active"},
            "invalid_native_response", "Unknown native Thread status.")
    flags = status.get("activeFlags", [])
    require(type(flags) is list and len(flags) <= 2 and all(type(f) is str and f in ACTIVE_FLAGS for f in flags),
            "invalid_native_response", "Unknown native Thread intervention flags.")
    return kind, list(flags)


class Workbench:
    def __init__(self, profiles, socket_path=None, *, allowed_threads=(), caller_thread=None,
                 enabled_operations=("read",), receipt_log=None, artifacts=None,
                 bootstrap=None, timeout=15.0, _native=None, _branch_guard=None):
        self.profiles = profiles
        self.workspace = str(profiles.workspace)
        self.allowed_threads = frozenset(native_id(t) for t in allowed_threads)
        self.caller_thread = native_id(caller_thread) if caller_thread is not None else None
        self.operations = frozenset(enabled_operations)
        require(self.operations <= OPERATIONS, "invalid_configuration", "Unknown application operation.")
        require(self.operations <= {"read"} or (self.caller_thread is not None and isinstance(receipt_log, ReceiptLog)),
                "invalid_configuration", "Native mutations require an explicit caller identity and owned receipt log.")
        self.receipts, self.artifacts, self.bootstrap = receipt_log, artifacts, bootstrap
        self._branch_guard = _branch_guard
        # Alternative in-memory authorities are useful for offline verification.
        # A caller cannot combine one with a real native writer and skip the
        # workspace owner by omitting the new guard or supplying another cwd.
        if self.operations - {'read'} and (_native is None or isinstance(_native, NativeClient)):
            from .profiles import ProfileAccess
            require(type(profiles) is ProfileAccess, 'profile_authority_required',
                    'A real native writer requires the pinned workspace Profile authority.')
        self._native = _native if _native is not None else NativeClient(socket_path, timeout=timeout)

    def _operation(self, name, thread_id=None):
        require(name in self.operations, "operation_not_enabled", "The operator has not enabled this application operation.")
        if thread_id is not None:
            native_id(thread_id)
            require(thread_id in self.allowed_threads, "thread_not_authorized", "Thread is outside the operator's selected application scope.")
            if name != "read":
                require(thread_id != self.caller_thread, "self_call_refused", "Do not mutate or wait on the caller's own active Conversation.")

    def profiles_available(self):
        self._operation("read")
        return self.profiles.list()

    def _legacy_guard(self, profile, thread_id=None):
        guard = getattr(self.profiles, "legacy_guard", None)
        return guard(profile, thread_id) if guard is not None else nullcontext()

    @staticmethod
    def _check_activation(session, owner):
        """Check the existing authority's observation inside its lock before each effect."""
        if owner is None and session.main_activation is None:
            return  # Older peers and paths without an ordinary Main designation.
        require(type(owner) is dict and owner.get("state") == "MAIN"
                and owner.get("profile") == session.profile and owner.get("thread") == session.thread_id
                and owner.get("session") == session.session_id and type(owner.get("activation")) is int
                and owner["activation"] == session.main_activation,
                "main_changed", "Check prior acceptance and attach to the current Main before any new request.")

    def _attachment(self, profile, thread_id):
        self._operation("read", thread_id)
        # Check selection before reading any Profile recovery payload or native history.
        with self._legacy_guard(profile, thread_id) as owner:
            binding = self.profiles.binding(thread_id)
        require(type(binding) is dict and binding.get("profile") == profile,
                "profile_unconfirmed", "The selected Thread has no matching confirmed Profile.")
        recovery = self.profiles.recovery(profile, thread_id)
        branch = (recovery.get("relation") or {}).get("kind") == "branch"
        if branch:
            require(self._branch_guard is not None, "branch_unavailable",
                    "Branch research requires an explicitly admitted local transport.")
        native = self._native.read_thread(thread_id)
        thread_state(native)
        reference = resolve_session_reference(profile, thread_id, self.workspace, binding, recovery, native)
        self._check_activation(reference, owner)
        if branch:
            self._branch_guard(reference)
        return reference, native, binding, recovery

    def _capacity_snapshot(self, profile, thread_id, session_id):
        reference, native, _, _ = self._attachment(profile, thread_id)
        require(reference.session_id == session_id, "session_changed", "Selected native Session changed.")
        return reference, native.get("model"), native.get("reasoningEffort")

    def model_settings(self, profile, thread_id, session_id):
        """Only selected Thread settings from the same authorized read, without history."""
        _, model, effort = self._capacity_snapshot(profile, thread_id, session_id)
        return model, effort

    def attach(self, profile, thread_id, *, resume=False, expected_activation=_CURRENT_ATTACHMENT, expected_session=None):
        """Select now, or require the original writer when continuing a remote selection."""
        return self._attach(profile, thread_id, resume, expected_activation=expected_activation,
                            expected_session=expected_session)

    def _attach(self, profile, thread_id, resume, *, main=None, expected_activation=_CURRENT_ATTACHMENT, expected_session=None):
        require(type(resume) is bool, "invalid_contract", "Resume is an explicit boolean operation choice.")
        reference, native, binding, recovery = self._attachment(profile, thread_id)
        if expected_session is not None:
            require(reference.session_id == native_id(expected_session), "session_changed",
                    "The original native Session changed. Review the current destination.")
        if expected_activation is not _CURRENT_ATTACHMENT:
            reference.require_activation(expected_activation)
        if main is not None:
            main_origin(native)
        if resume:
            self._operation("resume", thread_id)
            require(native.get("status", {}).get("type") in {"idle", "notLoaded"},
                    "thread_busy", "Native Thread must be idle before explicit resume.")
            previous = reference
            with self._legacy_guard(profile, thread_id) as owner:
                self._check_activation(reference, owner)
                if main is not None:
                    self._check_main(reference, main)
                native = self._native.resume(thread_id)
            thread_state(native)
            reference = resolve_session_reference(profile, thread_id, self.workspace, binding, recovery, native)
            if main is not None:
                main_origin(native)
            require(reference == previous, "session_changed", "Resume returned a different native Session.")
            if (recovery.get("relation") or {}).get("kind") == "branch":
                self._branch_guard(reference)
        if main is not None:
            self._check_main(reference, main)
        return reference

    def _check_main(self, reference, selected):
        require(reference.session_id == selected.get("session")
                and (reference.main_activation is None or selected.get("activation") == reference.main_activation)
                and self.profiles.main_target(reference.profile) == selected,
                "main_changed", "Main authority changed during attachment.")

    def attach_main(self, profile, *, resume=False):
        """Attach to the exact selected Main within the existing Thread allowlist."""
        selected = dict(self.profiles.main_target(profile))
        require(selected.get("state") == "MAIN" and selected.get("profile") == profile, "main_unavailable",
                "The selected Profile needs a confirmed Main before attachment.")
        return self._attach(profile, selected["thread"], resume, main=selected)

    def _refresh(self, session):
        require(type(session) is SessionReference, "invalid_contract", "Use a validated Session reference.")
        current, native, _, _ = self._attachment(session.profile, session.thread_id)
        require(current.main_activation == session.main_activation, "main_changed",
                "Check the original receipt. Attach to the current Main before submitting a new request.")
        require(current == session, "session_changed", "The existing native Session reference changed.")
        return native

    def submit(self, session, request):
        return self._submit(session, build_request(request), str(uuid.uuid4()))

    def submit_expanded(self, session, specification, *, client_id):
        from .capacity import ExpandedRequest
        require(type(specification) is ExpandedRequest, "invalid_contract", "Expected validated expanded text.")
        native_id(client_id)
        return self._submit(session, specification, client_id)

    def reconcile_expanded(self, session, client_id, digest):
        from .capacity import ExpandedRequest
        native_id(client_id)
        self._operation("read", session.thread_id)
        self._refresh(session)
        rows = [row for row in self._pages("queue", session.thread_id)
                if type(row) is dict and row.get("clientUserMessageId") == client_id]
        require(len(rows) == 1, "commit_unresolved", "The exact queued submission is not uniquely observable.")
        inputs = rows[0].get("input")
        require(type(inputs) is list and inputs and all(type(part) is dict and type(part.get("text")) is str
                for part in inputs), "commit_unresolved", "Queued selection unavailable.")
        prefix = "Explicitly selected context:\n"
        spec = ExpandedRequest(inputs[0]["text"], tuple(part["text"].removeprefix(prefix) for part in inputs[1:]))
        require(spec.sha256 == digest and spec.native_input() == inputs, "commit_unresolved", "Queue content differs.")
        ref = RequestReference(session, rows[0].get("id"), client_id, digest)
        with self._legacy_guard(session.profile, session.thread_id) as owner:
            self._check_activation(session, owner)
            self.receipts.record(ref)
        return ref

    def _submit(self, session, specification, client_id):
        require(type(session) is SessionReference, "invalid_contract", "Use a validated Session reference.")
        self._operation("submit", session.thread_id)
        native = self._refresh(session)
        require(native.get("status", {}).get("type") == "idle", "thread_busy",
                "Submission to an active/unloaded/unknown Thread is refused; no steering is performed.")
        try:
            with self._legacy_guard(session.profile, session.thread_id) as owner:
                self._check_activation(session, owner)
                queued = self._native.submit(session.thread_id, client_id, specification)
        except WorkbenchError as error:
            if error.acceptance_unknown:
                error.reference = {"thread_id": session.thread_id, "client_message_id": client_id,
                                   "request_sha256": specification.sha256}
            raise
        try:
            require(type(queued) is dict and queued.get("clientUserMessageId") == client_id
                    and queued.get("input") == specification.native_input(),
                    "queue_ack_mismatch", "Native queue acknowledgement differs from the selected request.")
            reference = RequestReference(session, queued.get("id"), client_id, specification.sha256)
        except WorkbenchError:
            error = WorkbenchError("acceptance_unknown", "Native queue acknowledgement is inconsistent; do not retry the selected request automatically.", acceptance_unknown=True)
            error.reference = {"thread_id": session.thread_id, "client_message_id": client_id,
                               "request_sha256": specification.sha256}
            raise error from None
        self.receipts.record(reference)
        return reference

    def start(self, reference):
        require(type(reference) is RequestReference, "invalid_contract", "A native queue reference is required.")
        self._operation("start", reference.session.thread_id)
        native = self._refresh(reference.session)
        resolved, queued = self._resolve_request(reference)
        if resolved.turn_id is not None:
            require(self._find("turns", resolved.session.thread_id, resolved.turn_id) is not None,
                    "turn_not_resolved", "The exact correlated native Turn was not found.")
            # queue/add can auto-start. Returning its existing Turn is a read-only
            # reconciliation, never another queue/start or turn/steer mutation.
            return resolved
        require(native.get("status", {}).get("type") == "idle", "thread_busy",
                "Queue start on an active/unloaded/unknown Thread is refused.")
        require(queued is not None and queued.get("clientUserMessageId") == reference.client_message_id,
                "queue_not_resolved", "The exact acknowledged queue item is absent or mismatched; do not retry blindly.")
        try:
            with self._legacy_guard(reference.session.profile, reference.session.thread_id) as owner:
                self._check_activation(reference.session, owner)
                turn = self._native.start(reference.session.thread_id, reference.queue_id)
        except WorkbenchError as error:
            if error.acceptance_unknown:
                error.reference = reference.as_dict()
            raise
        try:
            require(type(turn) is dict and turn.get("status") in TERMINAL | {"inProgress"},
                    "invalid_native_response", "Native start acknowledgement is invalid.")
            updated = reference.with_turn(turn.get("id"))
        except WorkbenchError:
            error = WorkbenchError("acceptance_unknown", "Native start acknowledgement is inconsistent; inspect the retained native queue/Thread without retrying start.", acceptance_unknown=True)
            error.reference = reference.as_dict()
            raise error from None
        self.receipts.record(updated)
        return updated

    def _pages(self, kind, thread_id, turn_id=None):
        cursor, seen = None, set()
        for _ in range(20):
            if kind == "items":
                page = self._native.items(thread_id, turn_id, cursor)
            else:
                page = getattr(self._native, kind)(thread_id, cursor)
            require(type(page) is dict and type(page.get("data")) is list and len(page["data"]) <= 100,
                    "invalid_native_response", "Native page exceeds the selected response contract.")
            require(len(encoded(page)) <= getattr(self, "native_page_bytes", MAX_RESULT_BYTES), "result_too_large", "Native page exceeds the result byte bound.")
            yield from page["data"]
            cursor = page.get("nextCursor")
            if cursor is None:
                return
            require(type(cursor) is str and len(cursor) <= 4096 and cursor not in seen,
                    "invalid_cursor", "Invalid or repeated native pagination cursor.")
            seen.add(cursor)
        raise WorkbenchError("history_bound", "Selected native history exceeds the bounded page window; no absence is inferred.")

    def _find(self, kind, thread_id, identity):
        for row in self._pages(kind, thread_id):
            require(type(row) is dict, "invalid_native_response", "Native page member must be an object.")
            if row.get("id") == identity:
                return row
        return None

    def _resolve_request(self, reference):
        """Read-only exact clientId correlation; never infer a latest/nearby Turn.

        One bounded cross-Turn item scan avoids a nested scan of every Turn's
        history. Exhausted bounds remain explicit instead of claiming uniqueness
        or absence in an incomplete history window.
        """
        if reference.turn_id is not None:
            return reference, None
        matches = {}
        for entry in self._pages("items", reference.session.thread_id):
            require(type(entry) is dict and type(entry.get("item")) is dict,
                    "invalid_native_response", "Native correlation entries must contain an item.")
            item = entry["item"]
            if item.get("type") != "userMessage" or item.get("clientId") != reference.client_message_id:
                continue
            turn_id = native_id(entry.get("turnId"))
            from .contracts import opaque_id
            item_id = opaque_id(item.get("id"))
            matches.setdefault(turn_id, set()).add(item_id)
            require(len(matches) == 1, "correlation_ambiguous",
                    "The acknowledged client identity appears in multiple native Turns; no Turn is selected or retried.")
        queued = self._find("queue", reference.session.thread_id, reference.queue_id)
        if queued is not None:
            require(queued.get("clientUserMessageId") == reference.client_message_id,
                    "queue_ack_mismatch", "Existing native queue correlation differs.")
        if not matches:
            return reference, queued
        require(queued is None, "correlation_ambiguous",
                "The acknowledged client identity is both queued and in native history; reconcile without retrying.")
        turn_id = next(iter(matches))
        resolved = reference.with_turn(turn_id, correlation_item_id=min(matches[turn_id]))
        if self.receipts is not None:
            self.receipts.record(resolved)
        return resolved, None

    def status(self, reference):
        require(type(reference) is RequestReference, "invalid_contract", "A retained native request reference is required.")
        native = self._refresh(reference.session)
        native_status, active_flags = thread_state(native)
        reference, queued = self._resolve_request(reference)
        if reference.turn_id is None:
            if queued is not None:
                require(queued.get("clientUserMessageId") == reference.client_message_id,
                        "queue_ack_mismatch", "Existing native queue correlation differs.")
                state = "queued"
            else:
                # No unique observed clientId match: never guess the latest Turn.
                state = "unresolved"
        else:
            turn = self._find("turns", reference.session.thread_id, reference.turn_id)
            require(turn is not None, "turn_not_resolved", "The exact acknowledged native Turn was not found.")
            state = turn.get("status")
            require(state in TERMINAL | {"inProgress"}, "invalid_native_response", "Unknown native Turn status.")
        return {"reference": reference.as_dict(), "state": state, "source": "native_snapshot",
                "thread_status": native_status, "active_flags": active_flags,
                "progress": None, "event_replay_supported": False}

    def events(self, reference):
        snapshot = self.status(reference)
        reference = RequestReference.from_dict(snapshot["reference"])
        events = [{"kind": "snapshot", **snapshot}]
        for value in self._native.notifications():
            params = value.get("params", {})
            if type(params) is not dict or params.get("threadId") != reference.session.thread_id:
                continue
            turn = params.get("turn", {})
            turn_id = params.get("turnId") or (turn.get("id") if type(turn) is dict else None)
            if turn_id is not None and turn_id != reference.turn_id:
                continue
            events.append({"kind": "native_notification", "method": value["method"],
                           "thread_id": reference.session.thread_id, "turn_id": turn_id})
        return events

    def _completed_items(self, reference, limit=MAX_RESULT_BYTES):
        status = self.status(reference)
        reference = RequestReference.from_dict(status["reference"])
        require(status["state"] in TERMINAL, "not_ready", "The acknowledged native Turn is not terminal.")
        rows = []
        total_bytes = 2  # encoded JSON array brackets
        for entry in self._pages("items", reference.session.thread_id, reference.turn_id):
            require(type(entry) is dict and entry.get("turnId") == reference.turn_id
                    and type(entry.get("item")) is dict, "item_mismatch", "Native item belongs to another Turn.")
            require(not entry.get("outputDeferred"), "output_deferred", "Native output is deferred; no complete result is claimed.")
            total_bytes += len(encoded(entry["item"])) + int(bool(rows))
            rows.append(entry["item"])
            require(total_bytes <= limit, "result_too_large", "Selected result exceeds the total byte bound.")
        return status, reference, rows

    def result(self, reference):
        status, reference, items = self._completed_items(reference)
        return self._result(status, reference, items)

    def result_expanded(self, reference, limit):
        status, reference, items = self._completed_items(reference, limit)
        return self._result(status, reference, items)

    def _result(self, status, reference, items):
        messages = []
        for item in items:
            if item.get("type") == "agentMessage":
                require(type(item.get("text")) is str, "invalid_native_response", "Native agent text is invalid.")
                messages.append({"item_id": item["id"], "text": item["text"], "phase": item.get("phase")})
        ids = {item.get("id") for item in items}
        return {**status, "messages": messages, "code_execution": "inert_text_only",
                "artifacts": self.artifacts.descriptors(reference, ids) if self.artifacts else [],
                "error": None if status["state"] == "completed" else {"code": "native_" + status["state"]}}

    def artifact(self, reference, artifact_id):
        require(self.artifacts is not None, "artifact_not_authorized", "No operator-owned artifacts are registered.")
        _, reference, items = self._completed_items(reference)
        return self.artifacts.read(reference, artifact_id, {item.get("id") for item in items})

    def wait(self, reference, *, timeout=30.0, interval=0.2):
        require(type(reference) is RequestReference, "invalid_contract", "A retained native request reference is required.")
        require(type(timeout) in (int, float) and 0 <= timeout <= 1800
                and type(interval) in (int, float) and 0.01 <= interval <= 10,
                "invalid_configuration", "Wait bounds must be explicit and finite.")
        require(reference.session.thread_id != self.caller_thread,
                "self_call_refused", "Never wait synchronously on the caller's own Conversation.")
        deadline = time.monotonic() + timeout
        while True:
            snapshot = self.status(reference)
            reference = RequestReference.from_dict(snapshot["reference"])
            state = snapshot["state"]
            if state in TERMINAL:
                return self.result(reference)
            # Acknowledged native input may briefly disappear from the queue
            # before its userMessage/Turn becomes visible. Poll read-only until
            # the same deadline; do not resend, cancel or guess a nearby Turn.
            require(time.monotonic() < deadline, "wait_timeout", "Wait ended; accepted native work was not cancelled.")
            time.sleep(min(interval, max(0, deadline - time.monotonic())))

    def create_session(self, profile, agent_profile, task):
        self._operation("create")
        require(self.bootstrap is not None, "bootstrap_unavailable", "Configure the existing installed AgentProfile/source-free bootstrap adapter.")
        # The installed adapter obtains genuine parent selection; no public confirmation field.
        guard = getattr(self.profiles, 'legacy_bootstrap_guard', self._legacy_guard)
        with guard(profile, self.caller_thread):
            actor = self.bootstrap.create(self.profiles, self.caller_thread, profile, agent_profile, task)
        thread_id = native_id(actor["thread_id"])
        require(thread_id != self.caller_thread, "self_call_refused", "Bootstrap returned the parent Thread.")
        self.allowed_threads = self.allowed_threads | {thread_id}
        return self.attach(profile, thread_id)

    def close(self):
        self._native.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
