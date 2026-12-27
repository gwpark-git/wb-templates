"""Behavior oracles over synthetic authorities; no native mutation or AI calls."""
from dataclasses import replace
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from wb_python import (ArtifactAccess, ArtifactRegistration, ProfileAccess, ReceiptLog,
                       RequestReference, SessionReference, Workbench, WorkbenchError,
                       build_request, resolve_session_reference)

THREAD = "00000000-0000-4000-8000-000000000001"
PARENT = "00000000-0000-4000-8000-000000000002"
SESSION = "00000000-0000-4000-8000-000000000003"
TURN = "00000000-0000-4000-8000-000000000004"
CLIENT = "00000000-0000-4000-8000-000000000005"
OTHER = "00000000-0000-4000-8000-000000000006"
CWD = "/synthetic/workspace"


class FakeProfiles:
    workspace = Path(CWD)

    def __init__(self):
        self.recovered = []

    def list(self):
        return {"selected": {"entry": "profiles/selected/INDEX.org"}, "unselected": {"entry": "profiles/unselected/INDEX.org"}}

    def binding(self, thread_id):
        return {"profile": "selected", "confirmation": "Explicit synthetic fixture selection"}

    def recovery(self, profile, thread_id):
        self.recovered.append(profile)
        if profile != "selected":
            raise AssertionError("An unselected Profile body was requested")
        return {"state": "READY", "profile": profile, "thread_id": thread_id}


class FakeNative:
    def __init__(self):
        self.state = "idle"
        self.cwd = CWD
        self.queued = []
        self.turn_rows = []
        self.item_rows = []
        self.writes = []
        self.notes = []

    def read_thread(self, thread_id):
        return {"id": thread_id, "sessionId": SESSION, "cwd": self.cwd, "status": {"type": self.state}}

    def resume(self, thread_id):
        self.writes.append(("resume", thread_id))
        self.state = "idle"
        return self.read_thread(thread_id)

    def submit(self, thread_id, client_id, spec):
        self.writes.append(("submit", thread_id))
        row = {"id": "queue-1", "clientUserMessageId": client_id, "input": spec.native_input()}
        self.queued.append(row)
        return row

    def start(self, thread_id, queue_id):
        self.writes.append(("start", queue_id))
        self.queued.clear()
        self.turn_rows = [{"id": TURN, "status": "inProgress", "items": []}]
        return self.turn_rows[0]

    def queue(self, thread_id, cursor=None):
        return {"data": self.queued, "nextCursor": None}

    def turns(self, thread_id, cursor=None):
        return {"data": self.turn_rows, "nextCursor": None}

    def items(self, thread_id, turn_id, cursor=None):
        return {"data": self.item_rows, "nextCursor": None}

    def notifications(self):
        result, self.notes = self.notes, []
        return result

    def close(self):
        pass


class Foundation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wb-python-synthetic-")
        self.root = Path(self.tmp.name)
        self.native = FakeNative()
        self.profiles = FakeProfiles()
        self.receipts = ReceiptLog(self.root)
        self.wb = Workbench(self.profiles, allowed_threads=(THREAD, PARENT), caller_thread=PARENT,
                            enabled_operations=("read", "resume", "submit", "start", "create"),
                            receipt_log=self.receipts, _native=self.native)
        self.session = self.wb.attach("selected", THREAD)

    def tearDown(self):
        self.tmp.cleanup()

    def refusal(self, code, operation):
        with self.assertRaises(WorkbenchError) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def submit(self):
        return self.wb.submit(self.session, {"message": "Return inert synthetic code."})

    def completed(self):
        ref = self.wb.start(self.submit())
        self.native.turn_rows[0]["status"] = "completed"
        self.native.item_rows = [
            {"turnId": TURN, "item": {"type": "agentMessage", "id": "message-1", "text": "print('inert')"}},
            {"turnId": TURN, "item": {"type": "reasoning", "id": "reasoning-1", "content": ["private reasoning sentinel"]}},
            {"turnId": TURN, "item": {"type": "commandExecution", "id": "tool-1", "aggregatedOutput": "private tool sentinel"}},
        ]
        return ref

    def test_cross_authority_resolution_keeps_native_tree_and_thread_distinct(self):
        self.assertEqual(self.session.thread_id, THREAD)
        self.assertEqual(self.session.session_id, SESSION)
        self.assertNotEqual(self.session.thread_id, self.session.session_id)
        self.refusal("invalid_identifier", lambda: self.wb.attach("selected", "selected"))
        self.refusal("profile_unconfirmed", lambda: self.wb.attach("unselected", THREAD))
        self.assertNotIn("unselected", self.profiles.recovered)
        self.native.cwd = "/different/workspace"
        self.refusal("workspace_mismatch", lambda: self.wb.attach("selected", THREAD))
        self.assertEqual(self.native.writes, [])

    def test_branch_route_is_checked_on_attach_resume_and_existing_reference(self):
        recovery = {**self.profiles.recovery("selected", THREAD), "relation": {"kind": "branch"}}
        with patch.object(self.profiles, "recovery", return_value=recovery):
            self.refusal("branch_unavailable", lambda: self.wb.attach("selected", THREAD, resume=True))
            self.refusal("branch_unavailable", self.submit)
            self.assertEqual(self.native.writes, [])
            with patch.object(self.wb, "_branch_guard") as guard:
                self.wb.attach("selected", THREAD, resume=True)
                self.assertEqual([call.args for call in guard.call_args_list],
                                 [(self.session,), (self.session,)])
                guard.side_effect = WorkbenchError("revoked", "Admission revoked.")
                self.refusal("revoked", self.submit)
                self.assertEqual(self.native.writes, [("resume", THREAD)])

    def test_pure_resolution_rejects_unknown_binding_recovery_and_native_identity(self):
        args = ["selected", THREAD, CWD, self.profiles.binding(THREAD),
                self.profiles.recovery("selected", THREAD), self.native.read_thread(THREAD)]
        for index, value, expected in ((3, None, "profile_unconfirmed"),
                                       (4, {"state": "AWAITING_PROFILE"}, "recovery_mismatch"),
                                       (5, self.native.read_thread(OTHER), "thread_mismatch")):
            variant = list(args)
            variant[index] = value
            self.refusal(expected, lambda: resolve_session_reference(*variant))

    def test_request_is_selected_text_only_and_reads_no_ambient_context(self):
        with patch.object(Path, "read_bytes", side_effect=AssertionError("ambient read")):
            request = build_request({"message": "Explicit request", "context": ["Synthetic shape=(2,3)"]})
        self.assertEqual(request.native_input()[0]["text"], "Explicit request")
        self.assertIn("Synthetic shape=(2,3)", request.native_input()[1]["text"])
        for extra in ("files", "variables", "environment", "history", "kernel", "notebook", "path",
                      "command", "approvalPolicy", "sandbox", "model", "config"):
            self.refusal("invalid_contract", lambda: build_request({"message": "x", extra: "forbidden"}))
        self.refusal("invalid_text", lambda: build_request({"message": "", "context": []}))
        self.refusal("invalid_context", lambda: build_request({"message": "x", "context": {"file": "x"}}))
        self.refusal("invalid_text", lambda: build_request({"message": "x", "context": [{"shape": [2, 3]}]}))
        self.refusal("unsupported_schema", lambda: build_request({"message": "x", "schema": "other"}))
        self.refusal("invalid_text", lambda: build_request({"message": "x" * 32769}))

    def test_default_read_only_scope_busy_self_and_malformed_inputs_never_write(self):
        readonly = Workbench(self.profiles, allowed_threads=(THREAD,), _native=self.native)
        self.refusal("operation_not_enabled", lambda: readonly.submit(self.session, {"message": "x"}))
        self.refusal("thread_not_authorized", lambda: readonly.attach("selected", OTHER))
        for operation in (lambda: self.wb.submit({}, {}), lambda: self.wb.start({}),
                          lambda: self.wb.status({}), lambda: self.wb.result({}), lambda: self.wb.wait({})):
            self.refusal("invalid_contract", operation)
        parent = self.wb.attach("selected", PARENT)
        self.refusal("self_call_refused", lambda: self.wb.submit(parent, {"message": "x"}))
        self.refusal("self_call_refused", lambda: self.wb.attach("selected", PARENT, resume=True))
        self.native.state = "active"
        self.refusal("thread_busy", self.submit)
        self.refusal("thread_busy", lambda: self.wb.attach("selected", THREAD, resume=True))
        self.assertEqual(self.native.writes, [])

    def test_explicit_resume_uses_existing_id_and_no_overrides(self):
        self.native.state = "notLoaded"
        ref = self.wb.attach("selected", THREAD, resume=True)
        self.assertEqual(ref, self.session)
        self.assertEqual(self.native.writes, [("resume", THREAD)])

    def test_selected_main_must_match_before_resume_and_after_return(self):
        selected = dict(profile="selected", state="MAIN", thread=THREAD, session=SESSION, activation=1)
        changed = dict(selected, activation=2)
        self.native.state = "notLoaded"
        resume = lambda: self.wb.attach_main("selected", resume=True)
        for sequence in ([dict(selected, session=OTHER)], [selected, changed]):
            with patch.object(self.profiles, "main_target", create=True, side_effect=sequence):
                self.refusal("main_changed", resume)
                self.assertEqual(self.native.writes, [])
        with patch.object(self.profiles, "main_target", create=True, side_effect=[selected, selected, changed]):
            self.refusal("main_changed", resume)
            self.assertEqual(self.native.writes, [("resume", THREAD)])

    def test_selected_main_keeps_distinct_session_and_thread_ids(self):
        selected = dict(profile="selected", state="MAIN", thread=THREAD, session=SESSION, activation=1)
        with patch.object(self.profiles, "main_target", create=True, return_value=selected):
            for state, error in (("active", "thread_busy"), ("unknown", "invalid_native_response")):
                self.native.state = state
                self.refusal(error, lambda: self.wb.attach_main("selected", resume=True))
            self.native.state = "notLoaded"
            self.assertEqual(self.wb.attach_main("selected"), self.session)
            self.assertEqual(self.native.writes, [])
            self.assertEqual(self.wb.attach_main("selected", resume=True), self.session)
            self.assertEqual(self.native.writes, [("resume", THREAD)])

    def test_same_id_requires_current_activation_at_submit_start_and_resume(self):
        state = dict(profile="selected", state="MAIN", thread=THREAD, session=SESSION, activation=1)
        recovered = self.profiles.recovery("selected", THREAD)
        counts = {"locks": 0}
        rotate = None

        @contextmanager
        def guarded(profile, thread):
            counts["locks"] += 1
            if counts["locks"] == rotate:
                state["activation"] += 1
            yield dict(state)

        self.profiles.legacy_guard = guarded
        self.profiles.main_target = lambda p: dict(state)
        self.profiles.recovery = lambda p, t: dict(recovered, main_activation=state["activation"])
        old = RequestReference(self.session, "old", CLIENT, "a" * 64)
        old_hash = self.receipts.record(old)
        self.assertNotIn("main_activation", old.as_dict()["session"])
        self.assertEqual(self.receipts.read(old_hash), old)
        self.refusal("main_changed", self.submit)
        self.session = self.wb.attach_main("selected")
        self.assertEqual(self.session.main_activation, 1)
        state["activation"] += 1
        self.refusal("main_changed", self.submit)
        self.session = self.wb.attach_main("selected")
        rotate = counts["locks"] + 2
        self.refusal("main_changed", self.submit)
        self.assertEqual(self.native.writes, [])
        self.session = self.wb.attach_main("selected")
        ref = self.submit()
        self.assertEqual(ref.session.main_activation, 3)
        self.assertEqual(RequestReference.from_dict(ref.as_dict()), ref)
        self.assertEqual(self.receipts.read(self.receipts.reference_id(ref)), ref)
        for invalid in (None, True, 0, -1, "3"):
            raw = ref.as_dict()
            raw["session"]["main_activation"] = invalid
            self.refusal("invalid_contract", lambda: RequestReference.from_dict(raw))
        rotate = counts["locks"] + 2
        self.refusal("main_changed", lambda: self.wb.start(ref))
        self.assertEqual(self.native.writes, [("submit", THREAD)])
        self.native.state = "notLoaded"
        rotate = counts["locks"] + 2
        self.refusal("main_changed", lambda: self.wb.attach("selected", THREAD, resume=True))
        self.assertEqual(self.native.writes, [("submit", THREAD)])

    def test_subordinate_fork_and_temporary_metadata_do_not_authorize_main(self):
        selected = dict(profile="selected", state="MAIN", thread=THREAD, session=SESSION, activation=1)
        self.profiles.main_target = lambda p: selected
        self.native.state = "notLoaded"
        row = self.native.read_thread(THREAD)
        for conflict in ({"parentThreadId": PARENT}, {"forkedFromId": OTHER}, {"threadSource": "agent"},
                         {"ephemeral": True}, {"archived": True}):
            with self.subTest(conflict=conflict), patch.object(self.native, "read_thread", return_value=row | conflict):
                self.refusal("main_changed", lambda: self.wb.attach_main("selected", resume=True))
        self.assertEqual(self.native.writes, [])

    def test_native_queue_turn_receipts_and_fresh_client_reconnect(self):
        queued = self.submit()
        self.assertEqual(self.wb.status(queued)["state"], "queued")
        self.assertIsNone(queued.turn_id)
        queue_hash = self.receipts.record(queued)
        started = self.wb.start(queued)
        turn_hash = self.receipts.record(started)
        self.assertNotEqual(queue_hash, turn_hash)
        recovered = ReceiptLog(self.root).read(turn_hash)
        other = Workbench(self.profiles, allowed_threads=(THREAD,), _native=self.native)
        self.assertEqual(other.status(recovered)["state"], "inProgress")
        self.assertEqual(recovered.turn_id, TURN)
        self.assertEqual(other.status(queued)["state"], "unresolved")
        self.assertIsNone(other.status(recovered)["progress"])
        self.assertEqual([item[0] for item in self.native.writes], ["submit", "start"])

    def auto_started(self):
        queued = self.submit()
        self.native.queued.clear()
        self.native.state = "active"
        self.native.turn_rows = [{"id": TURN, "status": "inProgress", "items": []}]
        self.native.item_rows = [{"turnId": TURN, "item": {
            "id": "user-correlated", "type": "userMessage", "clientId": queued.client_message_id,
            "content": [{"type": "text", "text": "Synthetic selected request"}],
        }}]
        return queued

    def test_auto_started_queue_recovers_unique_native_turn_without_start_or_resend(self):
        queued = self.auto_started()
        before = list(self.native.writes)
        resolved = self.wb.start(queued)
        self.assertEqual(resolved.turn_id, TURN)
        self.assertEqual(resolved.correlation_item_id, "user-correlated")
        self.assertEqual(before, self.native.writes)
        # A new read-only client can use the original queue-only reference too.
        other = Workbench(self.profiles, allowed_threads=(THREAD,), _native=self.native)
        snapshot = other.status(queued)
        self.assertEqual(snapshot["state"], "inProgress")
        self.assertEqual(snapshot["reference"]["turn_id"], TURN)
        self.assertEqual(snapshot["reference"]["correlation_item_id"], "user-correlated")
        self.assertEqual(before, self.native.writes)
        # Reconciliation is append-only; the older queue-only receipt remains valid.
        old_hash = self.receipts.record(queued)
        new_hash = self.receipts.record(resolved)
        self.assertIsNone(self.receipts.read(old_hash).turn_id)
        self.assertEqual(self.receipts.read(new_hash), resolved)

    def test_recovered_reference_is_used_by_events_result_wait_and_artifact(self):
        queued = self.auto_started()
        self.native.turn_rows[0]["status"] = "completed"
        self.native.state = "notLoaded"  # Persisted history remains readable after disconnect.
        self.native.item_rows.append({"turnId": TURN, "item": {
            "id": "answer-correlated", "type": "agentMessage", "text": "print('inert')"}})
        payload = b"print('inert')\n"
        (self.root / "recovered.py").write_bytes(payload)
        registration = ArtifactRegistration("recovered", THREAD, TURN, "answer-correlated", "recovered.py",
                                            "text/x-python", len(payload), hashlib.sha256(payload).hexdigest())
        self.wb.artifacts = ArtifactAccess(self.root, (registration,))
        self.native.notes = [{"method": "turn/completed", "params": {"threadId": THREAD, "turnId": TURN}}]
        events = self.wb.events(queued)
        self.assertEqual(events[0]["reference"]["turn_id"], TURN)
        self.assertEqual(events[1]["turn_id"], TURN)
        result = self.wb.result(queued)
        self.assertEqual(result["reference"]["turn_id"], TURN)
        self.assertEqual(result["messages"][0]["text"], "print('inert')")
        self.assertEqual(self.wb.wait(queued, timeout=0)["state"], "completed")
        self.assertEqual(self.wb.artifact(queued, "recovered"), payload)
        self.assertEqual([name for name, _ in self.native.writes], ["submit"])

    def test_missing_duplicate_and_pending_correlation_never_guess_or_retry(self):
        queued = self.auto_started()
        self.native.item_rows[0]["item"]["clientId"] = CLIENT
        self.assertEqual(self.wb.status(queued)["state"], "unresolved")
        self.assertIsNone(self.wb.status(queued)["reference"]["turn_id"])
        self.native.item_rows[0]["item"]["clientId"] = queued.client_message_id
        self.native.item_rows.append({"turnId": OTHER, "item": {
            "id": "duplicate-user", "type": "userMessage", "clientId": queued.client_message_id}})
        before = list(self.native.writes)
        self.refusal("correlation_ambiguous", lambda: self.wb.status(queued))
        self.refusal("correlation_ambiguous", lambda: self.wb.start(queued))
        self.assertEqual(before, self.native.writes)
        self.native.item_rows.pop()
        self.native.queued = [{"id": queued.queue_id, "clientUserMessageId": queued.client_message_id}]
        self.refusal("correlation_ambiguous", lambda: self.wb.start(queued))
        self.assertEqual(before, self.native.writes)

    def test_pending_queue_on_busy_thread_keeps_start_guard(self):
        queued = self.submit()
        self.native.state = "active"
        before = list(self.native.writes)
        self.refusal("thread_busy", lambda: self.wb.start(queued))
        self.assertEqual(before, self.native.writes)

    def test_wait_polls_unresolved_visibility_gap_without_resend_start_or_cancel(self):
        queued = self.submit()
        self.native.queued.clear()
        before = list(self.native.writes)
        polls = []
        def visible_items(thread, turn, cursor=None):
            polls.append((thread, turn))
            if len(polls) < 3:
                return {"data": [], "nextCursor": None}
            self.native.turn_rows = [{"id": TURN, "status": "completed", "items": []}]
            return {"data": [{"turnId": TURN, "item": {"id": "visible-user", "type": "userMessage", "clientId": queued.client_message_id}},
                             {"turnId": TURN, "item": {"id": "visible-answer", "type": "agentMessage", "text": "inert"}}], "nextCursor": None}
        self.native.items = visible_items
        result = self.wb.wait(queued, timeout=1, interval=0.01)
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["reference"]["turn_id"], TURN)
        self.assertGreaterEqual(len(polls), 3)
        self.assertEqual(before, self.native.writes)
        # A permanently missing match ends only at the wait deadline.
        self.native.items = lambda *_: {"data": [], "nextCursor": None}
        self.refusal("wait_timeout", lambda: self.wb.wait(queued, timeout=0))
        self.assertEqual(before, self.native.writes)

    def test_queue_ack_mismatch_is_unknown_acceptance_and_never_retried(self):
        def bad_ack(*_):
            self.native.writes.append(("submit", THREAD))
            return {"id": "queue-accepted-but-wrong", "clientUserMessageId": CLIENT, "input": []}
        self.native.submit = bad_ack
        error = self.refusal("acceptance_unknown", self.submit)
        self.assertTrue(error.acceptance_unknown)
        self.assertEqual(len(self.native.writes), 1)
        self.assertIn("client_message_id", error.as_dict()["reference"])

    def test_lost_native_ack_preserves_exact_submission_and_start_references(self):
        def lost(*_):
            self.native.writes.append(("lost", THREAD))
            raise WorkbenchError("acceptance_unknown", "Synthetic lost ack", acceptance_unknown=True)
        submit = self.native.submit
        self.native.submit = lost
        error = self.refusal("acceptance_unknown", self.submit)
        self.assertEqual(error.reference["thread_id"], THREAD)
        self.assertEqual(len(error.reference["client_message_id"]), 36)
        self.assertEqual(len(error.reference["request_sha256"]), 64)
        self.native.submit = submit
        ref = self.submit()
        self.native.start = lost
        error = self.refusal("acceptance_unknown", lambda: self.wb.start(ref))
        self.assertEqual(error.reference, ref.as_dict())

    def test_native_intervention_flags_remain_observable(self):
        ref = self.wb.start(self.submit())
        read = self.native.read_thread
        self.native.read_thread = lambda thread: {**read(thread), "status": {"type": "active", "activeFlags": ["waitingOnApproval"]}}
        snapshot = self.wb.status(ref)
        self.assertEqual(snapshot["state"], "inProgress")
        self.assertEqual(snapshot["thread_status"], "active")
        self.assertEqual(snapshot["active_flags"], ["waitingOnApproval"])
        self.assertIsNone(snapshot["progress"])

    def test_terminal_results_exclude_reasoning_and_tool_payloads_and_keep_code_inert(self):
        ref = self.completed()
        sentinel = self.root / "must-not-exist"
        self.native.item_rows[0]["item"]["text"] = "open(" + repr(str(sentinel)) + ", 'w').write('bad')"
        result = self.wb.result(ref)
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["code_execution"], "inert_text_only")
        self.assertEqual(len(result["messages"]), 1)
        self.assertNotIn("private reasoning sentinel", json.dumps(result))
        self.assertNotIn("private tool sentinel", json.dumps(result))
        self.assertFalse(sentinel.exists())
        self.native.item_rows[0]["turnId"] = OTHER
        self.refusal("item_mismatch", lambda: self.wb.result(ref))

    def test_wait_timeout_does_not_cancel_or_resubmit_and_events_are_not_replay(self):
        ref = self.wb.start(self.submit())
        before = list(self.native.writes)
        self.refusal("wait_timeout", lambda: self.wb.wait(ref, timeout=0))
        self.assertEqual(before, self.native.writes)
        self.native.notes = [
            {"method": "turn/started", "params": {"threadId": THREAD, "turnId": TURN}},
            {"method": "turn/started", "params": {"threadId": OTHER, "turnId": TURN}},
            {"method": "turn/completed", "params": {"threadId": THREAD, "turnId": OTHER}},
        ]
        events = self.wb.events(ref)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["kind"], "snapshot")
        self.assertFalse(events[0]["event_replay_supported"])

    def test_receipt_integrity_and_registered_artifact_scope(self):
        ref = self.completed()
        identity = self.receipts.record(ref)
        (self.root / (identity + ".json")).write_text("{}")
        self.refusal("receipt_integrity_error", lambda: self.receipts.read(identity))
        payload = b"print('still inert')\n"
        (self.root / "answer.py").write_bytes(payload)
        entry = ArtifactRegistration("answer", THREAD, TURN, "message-1", "answer.py", "text/x-python",
                                     len(payload), hashlib.sha256(payload).hexdigest())
        self.wb.artifacts = ArtifactAccess(self.root, (entry,))
        self.assertEqual(self.wb.artifact(ref, "answer"), payload)
        self.refusal("artifact_not_authorized", lambda: self.wb.artifact(ref, "other"))
        self.refusal("invalid_identifier", lambda: self.wb.artifact(ref, "../answer.py"))
        (self.root / "answer.py").write_bytes(b"tampered")
        self.refusal("artifact_integrity_error", lambda: self.wb.artifact(ref, "answer"))
        (self.root / "answer.py").unlink()
        (self.root / "actual.txt").write_bytes(payload)
        (self.root / "answer.py").symlink_to(self.root / "actual.txt")
        self.refusal("unsafe_path", lambda: self.wb.artifact(ref, "answer"))

    def test_missing_or_foreign_turn_and_pagination_never_guess_latest(self):
        ref = self.wb.start(self.submit())
        self.native.turn_rows[0]["id"] = OTHER
        self.refusal("turn_not_resolved", lambda: self.wb.status(ref))
        self.native.turns = lambda *_: {"data": [], "nextCursor": "same"}
        self.refusal("invalid_cursor", lambda: self.wb.status(ref))

    def test_create_delegates_genuine_parent_boundary_without_a_new_manager(self):
        seen = []
        class Bootstrap:
            def create(_, profiles, parent, profile, agent, task):
                seen.append((profiles.binding(parent), parent, profile, agent, task))
                return {"thread_id": OTHER, "name": agent, "id": 1}
        self.wb.bootstrap = Bootstrap()
        created = self.wb.create_session("selected", "P-Synthetic", "Explicit synthetic task")
        self.assertEqual(created.thread_id, OTHER)
        self.assertEqual(seen[0][0]["confirmation"], "Explicit synthetic fixture selection")
        self.assertEqual(self.native.writes, [])

    def test_profile_adapter_uses_pinned_authority_and_checks_selection_first(self):
        helper = self.root / "synthetic_helper.py"
        helper.write_text('''from pathlib import Path
def configuration(workspace): return Path(workspace), {}
def profiles(root, config): return {"selected":{"entry":"INDEX.org"}}
def bound(root, config, thread): return {"profile":"selected","confirmation":"synthetic"}
def startup(root, config, thread): return {"state":"READY","profile":"selected","thread_id":thread}
''')
        digest = hashlib.sha256(helper.read_bytes()).hexdigest()
        access = ProfileAccess(self.root, helper, digest)
        self.assertEqual(access.list(), {"selected": {"entry": "INDEX.org"}})
        self.assertEqual(access.recovery("selected", THREAD)["thread_id"], THREAD)
        self.refusal("profile_unconfirmed", lambda: access.recovery("unselected", THREAD))
        self.refusal("helper_capability_unavailable", lambda: access.recover_profile("selected", "selected"))
        helper.write_text(helper.read_text() + '''
def selected_recovery(root, config, profile, confirmation):
    if not confirmation.strip(): raise ValueError("explicit choice required")
    return {"state":"READY","profile":profile,"owner_path":"INDEX.org"}
''')
        selected = ProfileAccess(self.root, helper, hashlib.sha256(helper.read_bytes()).hexdigest())
        self.assertEqual({"state": "READY", "profile": "selected", "owner_path": "INDEX.org"},
                         selected.recover_profile("selected", "selected"))
        self.refusal("profile_authority_error", lambda: selected.recover_profile("selected", " "))
        helper.write_text("raise RuntimeError('changed')")
        self.refusal("helper_changed", lambda: ProfileAccess(self.root, helper, digest))


if __name__ == "__main__":
    unittest.main()
