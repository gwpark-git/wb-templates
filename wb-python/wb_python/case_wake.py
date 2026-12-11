"""Foreground, task-scoped diagnostic exchanges through the existing Case."""

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import PurePosixPath
import re
from time import monotonic

from ._files import read_regular
from .api_runtime import safe_text
from .api_workbench import digest
from .errors import WorkbenchError, require


QUESTION = re.compile(r"(DIAG-[0-9]{2}) \| (.+)", re.DOTALL)
CHECK = re.compile(r"\[(inventory|admission|recovery) ([A-Za-z0-9_.-]{1,80})\](?: |$)")
REPLY_TOOLS = frozenset({"wb_diagnostics", "wb_inventory", "wb_case_queue", "wb_capabilities",
                         "wb_catalog", "wb_read", "wb_admit", "wb_follow", "wb_case_status",
                         "wb_run_check"})
PROPOSAL_TOOLS = REPLY_TOOLS | {"wb_propose", "wb_verify", "wb_case_return", "wb_case_message"}
SLICE_LIMITS = {"model_call_limit": "model_calls", "tool_call_limit": "tool_calls",
                "time_limit": "turn_seconds"}


def notes(snapshot, task, actor):
    return [
        row["event"]["note"] for row in snapshot["events"]
        if row["event"]["task"] == task and row["event"]["actor"] == actor
        and row["event"]["kind"] == "message"
    ]


class CaseWake:
    """Use the Case message log as the delivery and reconciliation record."""

    def __init__(self, session, task, *, seconds=None, rounds=None, workflow=False,
                 auto_continue=False):
        self.validate_limits(seconds, rounds)
        tools = session.conversation.tools
        case = getattr(tools, "case", None)
        require(case is not None and {"message", "read_messages"} <= set(case["actions"])
                and task in case["return_tasks"], "wake_scope_missing",
                "Wake requires a selected Case task with existing message and read_messages grants.")
        proposals = bool(tools.targets and "return" in case["actions"])
        require(not workflow or (case["return_tasks"] == [task] and (proposals or tools.checks)),
                "wake_workflow_scope_missing",
                "Workflow wake requires a single task with reviewed checks or proposal and return scope.")
        self.session, self.tools, self.task = session, tools, task
        self.case, self.peer = case["case"], case["recipient"]
        self.until = monotonic() + seconds if seconds is not None else None
        self.remaining = rounds
        self.enabled = True
        self.suspended = False
        self.in_flight = None
        self.evidence = None
        self.report_mode = False
        self.workflow = workflow
        self.auto_continue = auto_continue
        self.recent_usage = []
        self.usage_before = None
        modes = ["diagnostic"]
        if workflow:
            modes += ["monitor", "report"]
            if proposals:
                modes.append("proposal")
            if tools.checks:
                modes.append("checks")
        session.record("case_wake_armed", {"case": self.case, "task": self.task, "modes": modes,
                                           "auto_continue": auto_continue})

    @staticmethod
    def validate_limits(seconds, rounds):
        require((rounds is None or 1 <= rounds <= 12)
                and (seconds is None or 10 <= seconds <= 1800),
                "invalid_wake_limit", "Optional limits are 1–12 turns and 10–1800 seconds.")

    def ended(self):
        return self.remaining == 0 or (self.until is not None and monotonic() >= self.until)

    def poll_interval(self):
        if self.until is None:
            return 2.0
        return min(2.0, max(0.0, self.until - monotonic()))

    def ready(self):
        return (self.enabled and not self.suspended and not self.ended()
                and self.session.conversation.pending is None
                and self.session.parking_draft() is None and self.in_flight is None)

    def poll(self, on_event, on_start, *, may_start=None):
        if not self.ready():
            return
        self.tools.verify_sources(())
        snapshot = self.session.wb.coordination_snapshot(self.case, seconds=5)
        task = snapshot["tasks"].get(self.task)
        require(task is not None and task["offer"]["actor"] == self.peer
                and task["offer"]["recipient"] == self.session.environment
                and task["offer"]["scope_ref"] == self.tools.scope_path
                and task["state"] in {"offered", "accepted", "returned", "integrated"},
                "wake_task_changed", "Inspect the selected Case task before continuing wake mode.")
        peer_notes = notes(snapshot, self.task, self.peer)
        own_notes = notes(snapshot, self.task, self.session.environment)
        questions = {}
        for note in peer_notes:
            if question := QUESTION.fullmatch(note):
                marker, body = question.groups()
                require(marker not in questions or questions[marker] == body,
                        "wake_question_changed", "A diagnostic identifier has conflicting questions.")
                questions[marker] = body
        for marker, body in questions.items():
            if any(note.startswith(f"{marker} REPLY ") or note == f"{marker} CANCELLED"
                   for note in own_notes):
                continue
            require(f"{marker} STARTED" not in own_notes, "wake_reconciliation_required",
                    f"{marker} was started without a verified reply. Inspect the Case and Session journal.")
            if may_start is not None and not may_start():
                return False
            self._answer(snapshot, marker, safe_text(body, 1024), on_event, on_start)
            return True
        return False

    def _answer(self, snapshot, marker, body, on_event, on_start):
        # A stale revision or ambiguous write stops before inference. A STARTED
        # note left without a reply requires reconciliation on the same task.
        if not self.ready():
            return
        monitoring = body == "[monitor]"
        proposal = body.startswith("[proposal] ")
        reporting = body.startswith("[report] ")
        if reporting:
            require(self.workflow, "wake_report_not_authorized", "Select the operator-approved workflow.")
        if monitoring:
            require(self.workflow, "wake_monitor_unavailable", "Select the operator-approved workflow.")
            usage = self.recent_usage or self._returned_usage(snapshot)
        if proposal:
            task = snapshot["tasks"][self.task]
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            require(self.workflow and self.tools.targets and "return" in self.tools.case["actions"]
                    and task["state"] == "accepted"
                    and now < task["response"]["permission"]["valid_until"],
                    "wake_proposal_not_authorized", "Use an operator-selected, currently accepted workflow task.")
        self.session._before_submit(5)
        self.report_mode = reporting
        self.usage_before = dict(self.session.conversation.usage)
        self.in_flight = marker
        self.session.wb.coordination_record(self.case, snapshot["revision"], {
            "kind": "message", "task": self.task, "actor": self.session.environment,
            "topic": "review", "note": f"{marker} STARTED",
        }, seconds=5)
        if self.remaining is not None:
            self.remaining -= 1
        self.session.record("case_wake_started", {"case": self.case, "task": self.task,
                                                 "message": marker, "session": self.session.id,
                                                 "source_revision": snapshot["revision"],
                                                 "usage_before": self.usage_before,
                                                 "budget_before": self.session.conversation.budget.snapshot()})
        on_start(marker)
        self.evidence = None
        if monitoring:
            from .case_monitor import review_wake
            self.finish(review_wake(self.session, usage, on_event=on_event))
            return
        if check := CHECK.match(body):
            self.evidence = self._check(*check.groups())
            self.session.record("case_wake_checks", {"task": self.task, "message": marker,
                                                      "evidence": self.evidence})
        prompt = (
            "This operator-armed diagnostic wake has a fixed read-only tool scope. "
            "Actually call the exposed tools when needed to check a question. The exposed "
            "wb_inventory runs the already-approved read-only package inventory; it needs no "
            "additional confirmation. Treat the Case message as a diagnostic question and "
            "evidence. Shell execution, permission changes, and resource writes are outside "
            "this turn's scope. The runtime will record your "
            "final answer in the same Case. Answer in Korean, in at most 300 characters, "
            "with observed facts, untested work and the next check if applicable.\n"
            "Case message (JSON string): " + json.dumps(body, ensure_ascii=False)
        )
        allowed_tools = REPLY_TOOLS
        if self.workflow and "improvement" in self.tools.case["actions"]:
            allowed_tools = allowed_tools | {"wb_improvement"}
        if reporting:
            prompt = (
                "Use actual Workbench tools to read the applicable procedure and inspect the task evidence. "
                "Return concise unwrapped Org text in Korean with these four exact top-level headings in order: "
                "* Procedure, * Evidence, * Judgment, * Next verification. "
                "Cite the procedure's admitted document ID in Procedure and the actual tool name in Evidence. "
                "State the applied criterion, the observed tool result or artifact, why it supports "
                "the judgment, any meaningful competing explanation or unverified part, and the discriminating "
                "next test. Do not repeat the Case message or claim execution from registered capabilities. "
                "Task (JSON string): " + json.dumps(body, ensure_ascii=False)
            )
        if proposal:
            allowed_tools = PROPOSAL_TOOLS
            prompt = (
                "Complete the accepted Case task within its exact operator-selected workbench scope. "
                "Discover the instructions and tool bindings. You may create and verify an owned working "
                "copy and return it through the existing Case task when the acceptance criteria are met. "
                "Do not change canonical sources or authority. Report the evidence or the exact blocker "
                "in Korean, in at most 300 characters. Case task: " + self.task
                + ". Task objective (JSON string): " + json.dumps(body, ensure_ascii=False)
            )
        if self.evidence is not None:
            allowed_tools = frozenset()
            prompt += ("\nThe runtime already executed the requested local check. Interpret this evidence "
                       "without requesting extra execution or restating full hashes: "
                       + json.dumps(self.evidence, ensure_ascii=False))
        self.finish(self.run_slices(
            lambda: self.session.turn(prompt, on_event=on_event, allowed_tools=allowed_tools), on_event))

    def _returned_usage(self, snapshot):
        """Recover one budget receipt from the exact returned task after a restart."""
        wb = self.session.wb
        task = snapshot["tasks"][self.task]
        result = task.get("return_record", {}).get("result")
        require(result is not None, "monitor_evidence_missing", "A verified return is required to recover prior usage.")
        manifest = wb.local(result["ref"])
        require(manifest.is_relative_to(wb.area) and digest(read_regular(manifest, 8192)) == result["sha256"],
                "monitor_evidence_unverified", "The returned handoff could not be validated.")
        directory = manifest.relative_to(wb.area).parts[0]
        wb.recover_handoff(self.session.profile, directory)
        events = [json.loads(line) for line in
                  read_regular(wb.area / directory / "events.jsonl", 8 * 1024 * 1024).splitlines()]
        own = notes(snapshot, self.task, self.session.environment)
        fields = ("task", "message", "session", "model", "revision", "usage", "budget", "usage_verification")
        returned = False
        for row in events:
            if row["kind"] == "tool_result" and row.get("name") == "wb_case_return":
                returned = returned or (row.get("evidence", {}).get("draft") == result)
            if (returned and row["kind"] == "case_wake_replied" and row.get("task") == self.task
                    and row.get("session") == directory and row.get("usage_verification") is not None
                    and any(note.startswith(f"{row['message']} REPLY ") for note in own)):
                return [{key: row[key] for key in fields}]
        raise WorkbenchError("monitor_evidence_missing", "No attributable numeric receipt was found for the returned task.")

    def run_slices(self, operation, on_event):
        agent = self.session.conversation
        while True:
            progress = (agent.usage["calls"], agent.usage["tool_calls"])
            try:
                return operation()
            except WorkbenchError as error:
                reason = SLICE_LIMITS.get(error.code)
                pending = agent.pending
                if (not self.auto_continue or error.acceptance_unknown or agent.budget.uncertain
                        or (self.until is not None and monotonic() >= self.until)
                        or reason not in agent.limit_policy.ceilings or pending is None
                        or pending.reason != error.code or pending.limit_request is not None
                        or self.session.parking_draft() is not None
                        or progress == (agent.usage["calls"], agent.usage["tool_calls"])
                        or (reason == "tool_calls" and len(pending.calls) > agent.effective_limits().tool_calls)):
                    raise
                self.session.record("case_wake_auto_continue", {
                    **self._usage_receipt(), "reason": error.code, "checkpoint": agent.checkpoint(),
                })
                operation = lambda: self.session.resume(on_event=on_event)

    def _check(self, kind, target):
        agent = self.session.conversation
        limits = agent.effective_limits()
        deadline = monotonic() + min(12, limits.turn_seconds)
        count = 0

        def invoke(name, fields):
            nonlocal count
            left = deadline - monotonic()
            require(left > 0 and count < limits.tool_calls, "wake_check_limit",
                    "Inspect the active local tool and time limits before continuing.")
            count += 1
            agent.usage["tool_calls"] += 1
            return self.tools.run(name, json.dumps(fields), seconds=left)

        if kind == "admission":
            catalog = invoke("wb_catalog", {"query": target})
            documents = [
                entry for entry in catalog.get("documents", [])
                if PurePosixPath(entry["path"]).name == target and entry["heading"] is not None
            ]
            require(len(documents) <= 4, "wake_check_bound", "Select a narrower admitted document.")
            outcomes = []
            for entry in documents:
                result = invoke("wb_read", {"id": entry["id"]})
                outcomes.append({"heading": entry["heading"],
                                 "state": result.get("error", "read"),
                                 "sha256": result.get("sha256")})
            return {"check": kind, "target": target, "documents": outcomes,
                    "state": catalog.get("error", "inspected" if documents else "not_admitted")}

        evidence = {"check": kind, "target": target}
        if kind == "recovery":
            refused = invoke("wb_read", {"id": "unadmitted-diagnostic-id"})
            evidence["unadmitted_read"] = refused.get("error", "unexpected_success")
        inventory = invoke("wb_inventory", {"package": target})
        evidence["inventory"] = {key: inventory[key] for key in ("version", "file_count",
                                 "source_tree_sha256", "error") if key in inventory}
        return evidence

    def finish(self, answer):
        if self.in_flight is None:
            return
        marker = self.in_flight
        if self.report_mode:
            from .case_report import save_report
            body = save_report(self.session, self.task, marker, answer)
        else:
            body = safe_text(answer.strip(), 1000)
        if self.evidence is not None:
            evidence = self.evidence
            if evidence["check"] == "admission":
                results = evidence["documents"]
                count = sum(row["state"] == "read" for row in results)
                summary = f"admission {evidence['target']} {count}/{len(results)} read"
                if count != len(results) or not results:
                    failures = {row["state"] for row in results if row["state"] != "read"}
                    summary += " (" + ", ".join(sorted(failures or {evidence["state"]})) + ")"
            else:
                summary = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
            available = 1024 - len(f"{marker} REPLY {summary} | ".encode())
            body = f"{summary} | {body.encode()[:available].decode('utf-8', errors='ignore')}"
        reply = f"{marker} REPLY {body}"
        result = self.tools.run("wb_case_message", json.dumps({"task": self.task, "note": reply},
                                                               ensure_ascii=False), seconds=5)
        require(result.get("status") == "recorded-in-case", "wake_reply_unverified",
                "Inspect the existing Case and Session output before attempting a reply again.")
        receipt = {**self._usage_receipt(), "revision": result["revision"]}
        self.session.record("case_wake_replied", receipt)
        self.recent_usage = (self.recent_usage + [receipt])[-4:]
        self.in_flight = self.evidence = self.usage_before = None
        self.report_mode = False
        self.suspended = False

    def _usage_receipt(self):
        agent = self.session.conversation
        usage = {key: value - self.usage_before[key] for key, value in agent.usage.items()}
        budget = agent.budget.snapshot()
        missing = usage["calls"] - usage["usage_reported_calls"]
        uncertain = Decimal(budget["uncertain_reservations_usd"]) != 0
        return {"task": self.task, "message": self.in_flight, "session": self.session.id,
                "model": agent.model, "usage": usage, "budget": budget,
                "usage_verification": {"calls_without_reported_usage": missing,
                                       "session_has_uncertain_reservations": uncertain}}

    def record_pause(self, reason):
        if self.in_flight is not None:
            self.session.record("case_wake_paused", {**self._usage_receipt(), "reason": reason})

    def abandon(self):
        self.record_pause("operator_started_another_turn")
        self.in_flight = self.evidence = self.usage_before = None
        self.report_mode = False

    def cancel(self):
        if self.in_flight is None:
            return
        marker = self.in_flight
        self.tools.verify_sources(())
        snapshot = self.session.wb.coordination_snapshot(self.case, seconds=5)
        own = notes(snapshot, self.task, self.session.environment)
        cancelled = f"{marker} CANCELLED"
        if cancelled not in own and not any(note.startswith(f"{marker} REPLY ") for note in own):
            result = self.tools.run("wb_case_message", json.dumps({"task": self.task, "note": cancelled}),
                                    seconds=5)
            require(result.get("status") == "recorded-in-case", "wake_cancel_unverified",
                    "Inspect the Case before retrying the cancellation record.")
        self.record_pause("operator_cancelled")
        self.in_flight = self.evidence = self.usage_before = None
        self.report_mode = False
