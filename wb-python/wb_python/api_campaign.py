"""Foreground operational tasks over the Session journal and existing Workbench tools."""

from hashlib import sha256
import json
import os
import re
import stat
from time import monotonic, sleep
from uuid import uuid4

from ._files import no_links
from .api_runtime import encoded, safe_text
from .errors import WorkbenchError, require


ITEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}", re.ASCII)
READ_EVIDENCE = {"wb_open", "wb_open_many", "wb_read"}
WRITE_EVIDENCE = {"wb_workfile", "wb_case_return", "wb_review"}
SLICE_ERRORS = {"model_call_limit", "tool_call_limit", "time_limit"}
CONTEXT_ERRORS = {"provider_context_limit", "provider_payload_limit"}


def observed_evidence(name, result):
    """Only closed, successful observations can satisfy an item."""
    if result.get("error"):
        return False
    if name in READ_EVIDENCE:
        return bool(result.get("sha256") or (result.get("documents") and not result.get("errors")))
    if name in {"wb_exec", "wb_run_check"}:
        return result.get("status") == "passed"
    if name == "wb_verify":
        return result.get("syntax", {}).get("state") in {"passed", "inapplicable"}
    return name in WRITE_EVIDENCE and bool(result.get("status"))


class Campaign:
    """One selected campaign. Items and receipts are incremental, Session-owned records."""

    def __init__(self, session, *, restored=None):
        self.session = session
        self.id = restored.id if restored is not None else str(uuid4())
        self.objective = restored.objective if restored is not None else None
        self.items = dict(restored.items) if restored is not None else {}
        self.receipts = dict(restored.receipts) if restored is not None else {}
        self.receipt_keys = dict(restored.receipt_keys) if restored is not None else {}
        self.milestones = dict(restored.milestones) if restored is not None else {}
        self.administrative_usage = dict(restored.administrative_usage) if restored is not None else {}
        self.status = "ready" if restored is not None else "idle"
        self.reason = "explicit_recovery" if restored is not None else None
        self.commit = None
        self.sequence = 0
        self.driving = False
        self.changed = 0
        self.checkpoint_at = None
        self.completion_candidate = restored.completion_candidate if restored is not None else None
        self.restore_from = restored

    def emit(self, operation, details):
        row = {"campaign": self.id, "seq": self.sequence + 1, "previous": self.commit,
               "operation": operation, "data": details}
        commit = sha256(encoded(row)).hexdigest()
        self.session.record("campaign_transition", {**row, "commit": commit})
        self.replay({**row, "commit": commit})

    def replay(self, row):
        payload = {key: row[key] for key in ("campaign", "seq", "previous", "operation", "data")}
        require(payload["campaign"] == self.id and payload["seq"] == self.sequence + 1
                and payload["previous"] == self.commit and sha256(encoded(payload)).hexdigest() == row["commit"],
                "campaign_journal_changed", "The selected campaign journal chain did not verify.")
        action, data = payload["operation"], payload["data"]
        if action == "open":
            self.objective = data["objective"]
            self.status, self.reason = "running", None
        elif action == "item":
            self.items[data["id"]] = {**data}
            self.changed += 1
        elif action == "receipt":
            self.receipts[data["id"]] = data
            self.receipt_keys[data["operation_key"]] = data["id"]
            self.changed += 1
        elif action == "milestone":
            self.milestones[data["id"]] = data
            self.changed += 1
        elif action == "state":
            self.status, self.reason = data["status"], data["reason"]
        elif action == "checkpoint":
            self.checkpoint_at = data
        elif action == "usage":
            field = data["field"]
            self.administrative_usage[field] = self.administrative_usage.get(field, 0) + data["amount"]
        elif action == "completion_candidate":
            self.completion_candidate = data["summary"]
        else:
            require(action in {"report", "response", "slice", "reassessment"}, "campaign_journal_changed",
                    "The selected campaign transition is unknown.")
        self.commit, self.sequence = row["commit"], payload["seq"]

    def start(self, message):
        require(self.status in {"idle", "ready"}, "campaign_active", "Use /continue for the selected campaign.")
        objective = self.objective if self.restore_from is not None else message
        linkage = None if self.restore_from is None else {
            "session": self.restore_from.recovered_session, "commit": self.restore_from.commit}
        self.emit("open", {"objective": objective, "resumed_from": linkage})
        self.checkpoint_at = self.session.latest_task_checkpoint
        self.restore_from = None

    def next_item(self):
        return next((row for row in self.items.values()
                     if row["status"] == "ready" and
                     all(self.items[key]["status"] == "verified" for key in row["after"])), None)

    def summary(self):
        counts = {}
        for item in self.items.values():
            status = item["status"]
            counts[status] = counts.get(status, 0) + 1
        selected = self.next_item()
        return {"campaign": self.id, "status": self.status, "reason": self.reason, "items": counts,
                "verified_milestones": len(self.milestones),
                "administrative_usage": self.administrative_usage.copy(),
                "next_item": selected["id"] if selected else None, "last_checkpoint": self.checkpoint_at}

    def item_page(self, cursor):
        rows = []
        for key, item in sorted(self.items.items()):
            if key > cursor:
                rows.append(item)
                if len(rows) > 12:
                    break
        result = {"entries": rows[:12], **self.summary()}
        if len(rows) > 12:
            result["next_after"] = rows[11]["id"]
        current = self.next_item()
        result["receipts"] = [r for r in self.receipts.values() if current and r["item"] == current["id"]][-12:]
        return result

    def record_evidence(self, name, arguments, result):
        current = self.next_item()
        if not self.driving or current is None or not observed_evidence(name, result):
            return None
        identity = sha256(encoded((current["id"], name, arguments, result))).hexdigest()
        if identity not in self.receipts:
            # Progress is keyed to the operation, not transient result envelopes or repeated calls.
            key = sha256(encoded((current["id"], name, arguments))).hexdigest()
            if key in self.receipt_keys:
                return self.receipt_keys[key]
            self.emit("receipt", {"id": identity, "operation_key": key, "item": current["id"], "tool": name,
                                  "result_sha256": sha256(encoded(result)).hexdigest()})
        return identity

    def handle(self, tools, action, item, objective, acceptance, dependencies, evidence, note):
        require(self.driving and self.status == "running", "campaign_inactive", "The operator must explicitly start a sustained task.")
        if action == "status":
            return self.item_page(item)
        if action == "report":
            safe_text(note, 3000)
            self.emit("report", {"item": item, "text": note})
            if self.report is not None:
                self.report(note)
            return {"status": "reported", **self.summary()}
        if action == "finish":
            safe_text(note, 3000)
            require(self.items and all(row["status"] == "verified" for row in self.items.values()),
                    "campaign_incomplete", "Verify all planned items and resolve or satisfy outstanding dependencies.")
            self.emit("completion_candidate", {"summary": note})
            return {"status": "ready_to_conclude", "verified_items": len(self.items)}
        require(ITEM.fullmatch(item), "campaign_item_id", "Select a stable task ID.")
        if action == "milestone":
            safe_text(note, 3000)
            completed = list(dict.fromkeys(dependencies.split()))
            require(completed and len(dependencies) <= 4096
                    and all(key in self.items and self.items[key]["status"] == "verified" for key in completed),
                    "milestone_unverified", "Supply the verified backlog items that satisfy the milestone.")
            data = {"id": item, "verified_items": completed, "summary": note}
            require(item not in self.milestones or self.milestones[item] == data, "milestone_changed", "Keep the existing milestone evidence.")
            if item not in self.milestones:
                self.emit("milestone", data)
            return self.summary()
        if action == "add":
            require(self.completion_candidate is None, "campaign_closing", "Conclude the verified campaign before planning new work.")
            safe_text(objective, 2000)
            safe_text(acceptance, 2000)
            after = list(dict.fromkeys(dependencies.split()))
            require(len(dependencies) <= 2048 and all(key in self.items and key != item for key in after),
                    "campaign_dependency", "Register prerequisite item IDs before their dependents.")
            value = {"id": item, "objective": objective, "acceptance": acceptance, "after": after, "status": "ready"}
            require(item not in self.items or self.items[item] == value, "campaign_item_conflict", "Use the existing item and its current state.")
            if item not in self.items:
                self.emit("item", value)
            return self.summary()
        row = self.next_item()
        require(row is not None and item == row["id"], "campaign_item_not_actionable", "Use the scheduled actionable item.")
        safe_text(note, 3000)
        if action == "verify":
            receipts = list(dict.fromkeys(evidence.split()))
            require(receipts and len(evidence) <= 4096
                    and all(key in self.receipts and self.receipts[key]["item"] == item for key in receipts),
                    "campaign_verification_missing", "Link successful tool receipts for this item's acceptance criterion.")
            value = {**row, "status": "verified", "verification": note, "receipts": receipts}
        elif action == "block":
            value = {**row, "status": "blocked", "blocker": note}
        elif action == "wait":
            require(evidence and getattr(tools, "case", None) and "read_messages" in tools.case["actions"],
                    "campaign_case_unavailable", "Select a task with a Case reception grant, or record the item as blocked.")
            case = tools.workbench.coordination_snapshot(tools.case["case"], seconds=5)
            require(tools._task(case, evidence, read_only=True), "campaign_case_unavailable", "Select an existing scoped task.")
            value = {**row, "status": "waiting", "blocker": note, "case_task": evidence,
                     "case_path": tools.case["case"], "case_revision": case["revision"], "case_events": len(case["events"])}
        else:
            raise WorkbenchError("campaign_action", "Use add, status, report, verify, block, wait or finish.")
        self.emit("item", value)
        return self.summary()

    def observe(self, tools):
        waiting = [row for row in self.items.values() if row["status"] == "waiting"]
        grant = getattr(tools, "case", None)
        if not waiting or not grant or "read_messages" not in grant["actions"]:
            return False
        tools.verify_sources(())
        snapshot = tools.workbench.coordination_snapshot(grant["case"], seconds=5)
        changed = False
        for row in waiting:
            if row["case_path"] != grant["case"] or row["case_revision"] == snapshot["revision"]:
                continue
            tools._task(snapshot, row["case_task"], read_only=True)
            matching = next((record for record in snapshot["events"][row["case_events"]:]
                             if record["event"].get("task") == row["case_task"]
                             and record["event"].get("actor") == grant["recipient"]
                             and record["event"].get("kind") in {"message", "respond", "return", "review", "verify"}), None)
            if matching:
                self.emit("item", {**row, "status": "ready", "receiving_revision": snapshot["revision"]})
                changed = True
        return changed

    def can_observe(self, tools):
        grant = getattr(tools, "case", None)
        return bool(grant and "read_messages" in grant["actions"] and any(
            row["status"] == "waiting" and row["case_path"] == grant["case"] for row in self.items.values()))

    def state(self, status, reason):
        if (self.status, self.reason) != (status, reason):
            self.emit("state", {"status": status, "reason": reason})

    def checkpoint(self):
        receipt = self.session.latest_task_checkpoint
        if receipt is not None and receipt != self.checkpoint_at:
            self.emit("checkpoint", receipt)

    def charge(self, field, amount):
        self.emit("usage", {"field": field, "amount": amount})

    def context(self, reassess=False):
        active = self.next_item()
        receipts = [row for row in self.receipts.values() if active and row["item"] == active["id"]][-12:]
        context = {"objective": self.objective, "current_item": active, "current_receipts": receipts, **self.summary()}
        if not self.items:
            guidance = "Create a backlog with explicit acceptance criteria via wb_campaign add. Begin actual work."
        elif active:
            guidance = "Execute the scheduled item. When verified, record its tool receipts and begin the next actionable item."
        else:
            guidance = ("Inspect the recorded item states. Select authorized independent work if any remains. "
                        "Call wb_campaign finish only after checking objective coverage and verifying all items.")
        if reassess:
            guidance += " No material progress was recorded. Reassess and take a different concrete action."
        return ("Continue the selected foreground campaign. Reports and checkpoints do not mark it complete.\n"
                + guidance + "\n" + encoded(context).decode())

    def drive(self, *, message=None, resume=False, delta=None, report=None, wait=None):
        session = self.session
        conversation = session.conversation
        tools = conversation.tools
        policy = session.runtime_policy
        automatic = (policy.fields["execution.continuation.enabled"] and
                     policy.fields["execution.continuation.automatic"])
        self.driving, self.report = True, report
        stalled = False
        retried_context = False
        retried_rate = False
        before = self.changed
        slice_progress = before
        seen = set()
        try:
            require(not resume or self.reason != "reconciliation_required", "campaign_reconciliation_required",
                    "Inspect the uncertain operation and its journal. Use /cancel before explicitly starting reconciled work.")
            if message is not None:
                self.start(message)
            if self.status == "waiting" and not self.next_item():
                if not self.can_observe(tools):
                    self.state("suspended", "case_reception_unavailable")
                    return ""
                if wait is None or not wait(lambda: self.observe(tools)):
                    return ""
            self.state("running", "explicit_resume" if resume else "active")
            action = (lambda: session.resume(on_event=delta)) if resume and conversation.pending else (
                lambda: session.turn(self.context() + ("\nOperator submission:\n" + message if message and message != self.objective else ""),
                                     on_event=delta, campaign=True))
            while True:
                try:
                    started = monotonic()
                    try:
                        answer = action()
                    finally:
                        if "turn_seconds" in conversation.limit_policy.ceilings:
                            self.charge("turn_seconds", monotonic() - started)
                except WorkbenchError as error:
                    self.checkpoint()
                    pending = conversation.pending
                    activity = pending.tool_activity if pending else set()
                    recover_slice = (error.code in SLICE_ERRORS and policy.fields["execution.continuation.continue_after_slice_limit"]
                                     and pending is not None and (activity - seen or self.changed != slice_progress))
                    recover_context = (error.code in CONTEXT_ERRORS and not retried_context and pending is not None
                                       and policy.fields["execution.continuation.continue_after_context_recovery"]
                                       and error.operation in {"request_response", "finish_response"})
                    recover_output = (automatic and error.code == "output_token_limit" and pending is not None
                                      and conversation.grow_output_allocation())
                    retry_after = (pending.retry_after if error.code == "provider_rate_limit" and pending is not None
                                   and not retried_rate and policy.fields["execution.continuation.continue_after_recoverable_error"]
                                   else None)
                    if automatic and (recover_slice or recover_context or recover_output or retry_after):
                        retried_context |= recover_context
                        retried_rate |= retry_after is not None
                        seen = set(activity)
                        slice_progress = self.changed
                        self.emit("slice", {"reason": error.code, "checkpoint": conversation.checkpoint()})
                        if retry_after is not None:
                            if report is not None:
                                report(f"Provider rate window. Resuming after {retry_after:g} seconds.")
                            sleep(retry_after)
                        action = lambda: session.resume(on_event=delta)
                        continue
                    reason = "reconciliation_required" if error.acceptance_unknown or error.operation == "append_session_event" else error.code
                    self.state("suspended", reason)
                    raise
                self.checkpoint()
                self.emit("response", {"answer_sha256": sha256(answer.encode()).hexdigest(),
                                       "actionable": self.summary()["next_item"]})
                if self.completion_candidate is not None:
                    require(all(row["status"] == "verified" for row in self.items.values()), "campaign_incomplete",
                            "The backlog changed during completion verification.")
                    self.emit("state", {"status": "completed", "reason": "verified_backlog",
                                        "summary": self.completion_candidate})
                    return answer
                if not automatic or not policy.fields["execution.continuation.continue_after_model_response"]:
                    self.state("suspended", "operator_policy_after_response")
                    return answer
                if report is not None:
                    report(None)
                if not self.next_item() and any(row["status"] == "waiting" for row in self.items.values()):
                    if not self.can_observe(tools):
                        self.state("suspended", "case_reception_unavailable")
                        return answer
                    self.state("waiting", "external_dependency")
                    if wait is None or not wait(lambda: self.observe(tools)):
                        return answer
                    self.state("running", "relevant_coordination_event")
                progressed = self.changed != before
                if stalled and not progressed:
                    reason = "no_authorized_actionable_work" if self.items and not self.next_item() else "persistent_no_progress"
                    self.state("suspended", reason)
                    return answer
                stalled = not progressed
                if stalled:
                    self.emit("reassessment", {"reason": "no_material_progress"})
                before = slice_progress = self.changed
                seen = set()
                retried_context = retried_rate = False
                action = lambda: session.turn(self.context(reassess=stalled), on_event=delta, campaign=True)
        except KeyboardInterrupt:
            if self.sequence and self.status != "completed":
                self.checkpoint()
                self.state("suspended", "operator_interrupted")
            raise
        finally:
            self.report = None
            self.driving = False


def recover_campaign(session, directory, ancestors=()):
    """Replay the latest hash-chained campaign from the selected Session journal."""
    require(directory.name not in ancestors, "campaign_journal_changed", "Campaign recovery references a cycle.")
    with os.fdopen(os.open(no_links(directory / "events.jsonl"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "campaign_journal_changed", "Use the original Session journal.")
        remaining = info.st_size
        campaign = None
        model_in_flight = False
        tool_in_flight = None
        unreconciled = False
        while remaining:
            raw = stream.readline(remaining)
            require(raw, "campaign_journal_changed", "A journal event could not be read.")
            remaining -= len(raw)
            if not raw.endswith(b"\n"):
                require(not remaining, "campaign_journal_changed", "An incomplete event was found inside the journal.")
                break
            try:
                row = json.loads(raw)
                kind = row["kind"]
                if campaign is not None and campaign.status == "running":
                    if kind == "model_started":
                        model_in_flight = True
                    elif kind in {"model_finished", "model_error", "model_interrupted"}:
                        model_in_flight = False
                        unreconciled |= (row.get("acceptance_unknown", False)
                                         or (kind == "model_finished" and row.get("response_id") is None))
                    elif kind == "campaign_operation_started":
                        tool_in_flight = row["id"]
                    elif kind == "tool_result" and row.get("id") == tool_in_flight:
                        tool_in_flight = None
                if kind != "campaign_transition":
                    continue
                if campaign is None or row["campaign"] != campaign.id:
                    require(row["operation"] == "open", "campaign_journal_changed", "The campaign opening event is missing.")
                    inherited = None
                    link = row["data"].get("resumed_from")
                    if link:
                        prior = session.wb._recovery_directory(session.profile, link["session"])
                        inherited = recover_campaign(session, prior, (*ancestors, directory.name))
                        require(inherited.commit == link["commit"], "campaign_journal_changed",
                                "The earlier campaign commit no longer matches.")
                    campaign = Campaign(session, restored=inherited)
                    campaign.id = row["campaign"]
                    model_in_flight = unreconciled = False
                    tool_in_flight = None
                campaign.replay(row)
            except (ValueError, KeyError, TypeError, AttributeError):
                raise WorkbenchError("campaign_journal_changed", "A committed campaign transition could not be verified.") from None
    require(campaign is not None, "campaign_unavailable", "The selected Session has no structured campaign record.")
    require(campaign.status != "completed", "campaign_completed", "This campaign already completed.")
    require(not (model_in_flight or tool_in_flight or unreconciled), "campaign_reconciliation_required",
            "Reconcile the prior journal's uncertain model or tool operation before using the saved task checkpoint.")
    campaign.recovered_session = directory.name
    return campaign
