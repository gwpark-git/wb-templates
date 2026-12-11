"""Run a finite Agent Profile review with a live Session's existing budget."""

from dataclasses import replace
import json
from pathlib import Path

from ._files import read_regular
from .api_runtime import Conversation, encoded, safe_text
from .api_workbench import ReadTools
from .errors import WorkbenchError, require


PROFILE = "P-Monitor"


def review_wake(session, evidence, *, on_event=None):
    """Allocate, execute, and retain one distinct read-only Monitor invocation."""
    require(evidence, "monitor_evidence_missing", "Complete a wake task in this Session before requesting review.")

    def review():
        session._before_submit(5)
        helper = session.wb.agent_helper
        caller = ("--name", PROFILE, "--caller", session.id)
        instance = helper("invoke", *caller, "--task", "Finite review of recent wake execution and usage",
                          "--runtime-agent", session.handle)
        reference = (*caller, "--id", str(instance["id"]))
        path = Path(instance["instance_path"]) / "snapshot.json"
        snapshot = json.loads(read_regular(path, 262144))
        require(snapshot["name"] == PROFILE, "role_mismatch", "The allocated Monitor snapshot disagrees.")
        persona = snapshot["persona"]
        role = encoded({key: persona[key] for key in ("purpose", "limits") if key in persona}).decode()
        active = session.conversation
        current = active.effective_limits()
        limits = replace(current, model_calls=1, tool_calls=0,
                         output_tokens=min(current.output_tokens, 384),
                         turn_seconds=min(current.turn_seconds, 45))

        def before_submit(remaining):
            session._before_submit(remaining)
            observed = helper("instance-status", *reference, seconds=min(remaining, 5))
            require(observed["state"] == "ACTIVE" and observed["runtime_agent"] == session.handle,
                    "instance_state_conflict", "The Monitor invocation is no longer active in this Session.")

        def monitor_event(kind, details):
            session.record(kind, {**details, "agent_profile": PROFILE, "agent_instance": instance["id"]})

        monitor = Conversation(active.client, active.model, active.budget, ReadTools(session.wb, ()),
                               monitor_event, limits=limits, reasoning=active.reasoning, role=role,
                               before_submit=before_submit)
        session.record("case_monitor_started", {"profile": PROFILE, "instance": instance["id"],
                                                "version": snapshot["version"]})
        failure = None
        try:
            result = monitor.turn(
                "Review the supplied numeric wake evidence in Korean, within 200 characters. "
                "Describe one observed limitation and one minimal next check. Treat the USD figures "
                "as local estimates. Codex consumption and provider billing are unknown. Evidence: "
                + encoded(evidence).decode(), on_event, allowed_tools=frozenset()
            )
            note = safe_text(result.strip(), 2048)
        except WorkbenchError as error:
            failure = error
            note = f"Monitor review ended with {error.code}. Inspect the Session usage and reservation events."
        except KeyboardInterrupt as error:
            failure = error
            note = "Operator interrupted the Monitor review. Inspect the Session usage and reservation events."
        finally:
            for key, value in monitor.usage.items():
                active.usage[key] += value
        outcome = session.directory / f"MONITOR-{instance['id']}.org"
        with outcome.open("x", encoding="utf-8") as stream:
            stream.write(note + "\n")
        evidence_path = session.log.relative_to(session.wb.workspace).as_posix()
        helper("note", *reference, "--body-file", str(outcome), "--evidence", evidence_path)
        helper("state", *reference, "--state", "DONE")
        require(helper("instance-status", *reference)["state"] == "DONE", "lifecycle_unconfirmed",
                "Inspect the Monitor's saved memory and invocation state.")
        session.record("case_monitor_finished", {"profile": PROFILE, "instance": instance["id"],
                                                 "usage": dict(monitor.usage),
                                                 "budget": active.budget.snapshot(),
                                                 "outcome": outcome.relative_to(session.wb.workspace).as_posix(),
                                                 "error": getattr(failure, "code", None)})
        if failure is not None:
            raise failure
        return f"{PROFILE}/{instance['id']:06d} | {note}"

    return session._run_operation(review)
