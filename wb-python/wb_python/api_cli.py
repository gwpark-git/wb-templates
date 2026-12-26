"""Thin terminal interface for the independent wb Python runtime."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import sys
from types import SimpleNamespace

from ._files import read_regular
from .api_diagnostics import diagnose
from .api_runtime import BUDGET_MODES, LIMIT_RANGES, MAX_PROMPT_BYTES, Budget, Limits, money, openai_client, safe_text
from .api_terminal import TerminalEditor, require_editor, terminal_colors_enabled
from .api_workbench import ApiWorkbench
from .api_campaign import Campaign, recover_campaign
from .case_wake import CaseWake
from .errors import WorkbenchError, require
from .runtime_policy import load_runtime_policy
from .workspace_execution import fork_saved_copies


TERMINAL_CONTROLS = dict.fromkeys(code for code in (*range(32), *range(127, 160)) if code not in (9, 10))


def emit(text, *, stream=None, end="\n", flush=False):
    stream = stream if stream is not None else sys.stdout
    if stream.isatty():
        text = text.translate(TERMINAL_CONTROLS)
    encoding = getattr(stream, "encoding", None)
    if encoding:
        text = text.encode(encoding, "backslashreplace").decode(encoding)
    print(text, file=stream, end=end, flush=flush)


def transcript_label(text, color):
    # Only fixed labels and format codes are styled. Prompt and response text
    # both go through emit(), which strips terminal controls on a TTY.
    if terminal_colors_enabled(sys.stdout):
        print(f"\x1b[1;{color}m{text}\x1b[0m", flush=True)
    else:
        emit(text, flush=True)


def show(value):
    emit(json.dumps(value, ensure_ascii=False, indent=2))


def report(failure, *, session=None, exiting=False):
    facts = [f"operation={failure.operation}"]
    if failure.resource:
        facts.append(f"resource={failure.resource}")
    if failure.cause:
        facts.append(f"cause={failure.cause}")
    facts.append(f"recovery={'restart' if exiting else failure.recovery}")
    emit(f"{failure.code} [{', '.join(facts)}] {failure.message}", stream=sys.stderr)
    if failure.action:
        emit(f"Action: {failure.action}", stream=sys.stderr)
    if session is not None:
        emit(f"Session {session.id} · {session.state} · {session.log}", stream=sys.stderr)


def limits_command(session, argument):
    parts = argument.split()
    if parts == ["reset"]:
        session.reset_limits()
    elif parts in (["approve"], ["decline"]):
        session.decide_limit_request(approve=parts == ["approve"])
    elif parts and parts != ["show"]:
        require(len(parts) == 2 and parts[1].isascii() and parts[1].isdigit(),
                "invalid_limit", "Use /limits [show|reset|approve|decline] or /limits FIELD INTEGER.")
        session.set_limits(**{parts[0]: int(parts[1])})
    show(session.conversation.limit_status())


def local_document_command(tools, command, argument):
    require(getattr(tools, "workspace_access", False), "workspace_scope_required",
            "Select an interactive Workspace scope for local discovery.")
    tools.verify_sources(())
    try:
        parts = shlex.split(argument)
    except ValueError:
        raise WorkbenchError("invalid_arguments", "Quote file paths, headings and phrases containing spaces.") from None
    if command == "/browse":
        require(len(parts) <= 2, "invalid_arguments", "Use /browse [DIRECTORY [AFTER]].")
        directory, after = (parts + ["", ""])[:2]
        show(tools.local_discovery.discover(directory, "list", after, float("inf")))
        return
    if command == "/search-next":
        require(len(parts) == 1, "invalid_arguments", "Use /search-next CURSOR.")
        show(tools.local_discovery.discover("", "next", parts[0], float("inf")))
        return
    require(1 <= len(parts) <= 2, "invalid_arguments", f"Use {command} VALUE [DIRECTORY or SELECTOR].")
    value, other = (parts + [""])[:2]
    if command == "/read":
        lines = other if re.fullmatch(r"[0-9]+:(?:[0-9]+|\*)(?:@[0-9]+)?", other) else ""
        page = tools.open_source(value, "" if lines else other, lines, float("inf"), local=True)
        emit(page["text"])
        if "next_lines" in page:
            emit(f"Use /read PATH {page['next_lines']} for the next page.")
    else:
        show(tools.local_discovery.discover(other, "path" if command == "/find" else "text", value, float("inf")))


def interact(session, case, wake=None, *, editor=None, initial_draft="", sustained=False, restored=None, recovery_copy=None):
    if editor is not None:
        return _interact(session, case, wake, editor, initial_draft, sustained, restored, recovery_copy)
    with TerminalEditor() as terminal:
        return _interact(session, case, wake, terminal, initial_draft, sustained, restored, recovery_copy)


def _interact(session, case, wake, editor, initial_draft="", sustained=False, restored=None, recovery_copy=None):
    def delta(event):
        emit(event["text"], end="", flush=True)

    def wake_pause(reason):
        if wake is not None:
            try:
                wake.record_pause(reason)
            except WorkbenchError as error:
                report(diagnose(error, "record_wake_usage", wake.task), session=session)

    def interrupt():
        if wake is not None:
            wake.enabled = False
            wake.suspended = True
        editor.discard()
        wake_pause("operator_interrupt")
        emit("\nLocal input or execution cancelled. Wake disarmed. "
             "Inspect /status. A submitted remote call can still complete and incur charges.", stream=sys.stderr)

    draft = initial_draft
    policy = getattr(session, "runtime_policy", None)
    campaign_enabled = policy is not None and policy.mode == "sustained-agentic" and wake is None
    print("Enter adds a line. Ctrl+S submits text. Ctrl+X runs a typed /command. Ctrl+C cancels.")
    print("Commands: /status, /context, /budget [MODE|retry], /participants, /case, /drop DOCUMENT_ID, /load PATH, /cancel, /continue, "
          "/limits [show|reset|approve|decline|FIELD INTEGER], /park [summary], /cancel-park, /quit [summary]")
    tools = session.conversation.tools
    # Scoped Workbench tools already resolved the canonical User Profile.
    user_id = getattr(tools, "user_id", None)
    user_label = user_id if isinstance(user_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", user_id) else "User"

    def campaign_report(message):
        if message:
            emit(f"\n[Progress] {message}", stream=sys.stderr, flush=True)
        else:
            info = session.campaign.summary()
            emit(f"\n[Campaign] {info['status']} · next: {info['next_item'] or 'reassessment'}",
                 stream=sys.stderr, flush=True)

    def wait_for_case(observe):
        emit("\nCampaign waiting on the authorized Case. Ctrl+C interrupts.", stream=sys.stderr, flush=True)
        interval = 1
        while not editor.input_ready(interval) and not editor.input_ready(0):
            if observe():
                return not editor.input_ready(0)
            interval = min(interval * 2, 8)
        return False

    def drive_campaign(**options):
        try:
            return session.campaign.drive(delta=delta, report=campaign_report, wait=wait_for_case, **options)
        finally:
            campaign = session.campaign
            if campaign.status in {"completed", "suspended", "waiting"}:
                emit(f"\n[Campaign] {campaign.status} · {campaign.reason}", stream=sys.stderr, flush=True)

    def run_foreground(action, *, continuing=False):
        if wake is not None or not getattr(tools, "foreground_continuation", False):
            return action()
        pending = session.conversation.pending
        seen = set(pending.tool_activity) if continuing and pending else set()
        tried_provider_recovery = False
        while True:
            try:
                return action()
            except WorkbenchError as error:
                pending = session.conversation.pending
                new_activity = (pending and error.code in {"model_call_limit", "tool_call_limit", "time_limit"}
                                and pending.tool_activity.difference(seen))
                provider_recovery = (pending and not tried_provider_recovery
                                     and error.code in {"provider_context_limit", "provider_payload_limit"}
                                     and error.operation in {"request_response", "finish_response"})
                if not (new_activity or provider_recovery):
                    raise
                tried_provider_recovery = tried_provider_recovery or bool(provider_recovery)
                seen = set(pending.tool_activity)
                session.record("foreground_auto_continue", session.conversation.checkpoint())
                emit("\nContinuing the active task in a new execution slice. Ctrl+C stops.", stream=sys.stderr)
                action = lambda: session.resume(on_event=delta)

    if getattr(tools, "workspace_access", False):
        print("Local workspace: /browse [DIR], /find QUERY [DIR], /search QUERY [DIR], /search-next CURSOR, /read PATH [SELECTOR].")
    if wake is not None:
        emit(f"Wake: watching {wake.task} for diagnostic questions. Use /sleep or /wake to control observation.")
    if initial_draft:
        emit("Recovered task checkpoint in the editor. Review or edit it, then use Ctrl+S to submit or Ctrl+C to discard.")
    if campaign_enabled:
        emit("Use /run (Ctrl+X) to arm the next Ctrl+S as sustained work, /mode interactive to disarm, /policy to inspect.")
    while True:
        try:
            if not draft and wake is not None and wake.ready():
                emit("wb-api [Wake]> ", end="", flush=True)
                while wake.ready():
                    if editor.input_ready(wake.poll_interval()) or editor.input_ready(0):
                        break
                    try:
                        replied = wake.poll(delta, lambda marker: emit(f"\nWake: {marker}", flush=True),
                                            may_start=lambda: not editor.input_ready(0))
                    except WorkbenchError as error:
                        wake.suspended = True
                        wake_pause(error.code)
                        editor.discard()
                        emit("\nWake paused. Review the Case and any /continue checkpoint.", stream=sys.stderr)
                        report(diagnose(error, "case_wake", wake.task), session=session)
                    else:
                        if replied:
                            editor.discard()
                            if not wake.ended():
                                emit("\nwb-api [Wake]> ", end="", flush=True)
                if wake.ended():
                    wake.enabled = False
                    emit("\nWake window ended. Interactive Session remains open.")
            submitted = editor.read(draft)
            draft = ""
        except EOFError:
            print()
            wake_pause("terminal_ended")
            return session.park("Terminal input ended. Review this Session's local event record before continuing.")
        except KeyboardInterrupt:
            draft = ""
            sustained, restored = False, None
            recovery_copy = None
            interrupt()
            continue
        command, _, argument = submitted.text.partition(" ") if submitted.command else ("", "", "")
        try:
            if command == "/status":
                status = session.status()
                if wake is not None:
                    status["case_wake"] = {"task": wake.task, "ready": wake.ready(),
                                           "armed": wake.enabled,
                                           "turns_remaining": wake.remaining,
                                           "deadline_configured": wake.until is not None,
                                           "in_flight": wake.in_flight}
                show(status)
            elif command == "/context":
                show(session.conversation.context_status())
            elif command == "/policy":
                require(policy is not None, "runtime_policy_unselected", "Choose a runtime policy at launch.")
                show(policy.inspect({**session.runtime_settings, "active_limits": session.conversation.limit_status(),
                                     "budget": session.conversation.budget.snapshot(), "next_submission":
                                     "sustained-agentic" if sustained else "interactive"}))
            elif command in {"/run", "/mode"}:
                requested = "sustained-agentic" if command == "/run" else argument.strip()
                require(requested in {"interactive", "sustained-agentic"}, "runtime_mode", "Use /mode interactive or /run.")
                require(requested == "interactive" or campaign_enabled, "campaign_disabled", "Select a sustained Runtime Policy.")
                sustained = requested == "sustained-agentic"
                emit(f"Next submission: {requested}.")
            elif command == "/budget":
                if argument.strip() not in {"", "show"}:
                    require(policy is None or policy.live_settings or argument.strip() == "retry",
                            "runtime_policy_fixed", "The selected policy requires a restart for local setting changes.")
                    session.configure_budget(argument.strip())
                show(session.conversation.budget.snapshot())
            elif command == "/sleep" and wake is not None:
                wake.enabled = False
                emit("Wake stopped. Interactive Session remains open.")
            elif command == "/wake" and wake is not None:
                require(session.conversation.pending is None and wake.in_flight is None and not wake.ended()
                        and session.parking_draft() is None, "wake_reconciliation_required",
                        "Reconcile pending work before arming Wake.")
                wake.enabled = True
                wake.suspended = False
            elif command == "/cancel":
                if wake is not None:
                    wake.enabled = False
                session.cancel_pending()
                if getattr(session, "campaign", None) and session.campaign.status != "completed":
                    session.campaign.state("suspended", "operator_cancelled")
                sustained, restored = False, None
                recovery_copy = None
                emit("Pending execution discarded. Wake remains disarmed.")
                if wake is not None:
                    wake.cancel()
            elif command == "/load":
                session.wb.verify_configuration()
                scoped = getattr(tools, "workspace_access", False)
                if scoped:
                    tools.verify_sources(())
                    path = tools.provider_discovery.file(argument.strip())
                else:
                    path = session.wb.local(argument.strip(), disclosure=True)
                require(path.suffix.lower() in {".org", ".md", ".txt"}, "invalid_prompt_file",
                        "Select a Workspace Org, Markdown, or text file.")
                maximum = getattr(session.conversation, "prompt_bytes", MAX_PROMPT_BYTES)
                data = (tools.provider_discovery.read_bytes(argument.strip(), maximum) if scoped
                        else read_regular(path, maximum))
                draft = safe_text(data.decode("utf-8"), maximum)
                emit("File loaded into the editor. Ctrl+S submits it.")
            elif command in {"/browse", "/find", "/search", "/search-next", "/read"}:
                local_document_command(tools, command, argument)
            elif command == "/participants":
                show(session.wb.runtime_status(session.profile))
            elif command == "/case":
                selected = case or session.status().get("workbench_scope", {}).get("coordination_case")
                require(selected is not None, "case_unselected", "Select an existing case with --case or a workbench scope.")
                show(session.wb.coordination_snapshot(selected))
            elif command == "/drop":
                removed = session.drop_source(argument.strip())
                emit(f"Removed the document grant and {removed} dependent turn(s) from model context.")
            elif command == "/continue":
                transcript_label("Assistant (continuing)", 32)
                if getattr(session, "campaign", None) and session.campaign.status in {"suspended", "waiting"}:
                    answer = drive_campaign(resume=True)
                else:
                    answer = run_foreground(lambda: session.resume(on_event=delta), continuing=True)
                if wake is not None:
                    wake.finish(answer)
                print()
            elif command == "/limits":
                require(policy is None or policy.live_settings or argument.strip() in {"", "show"},
                        "runtime_policy_fixed", "The selected policy requires a restart for local setting changes.")
                limits_command(session, argument)
            elif command == "/park":
                wake_pause("operator_park")
                if not argument and session.parking_draft() is not None:
                    return session.confirm_parking()
                return session.park(argument or "Operator parked the independent Session.")
            elif command == "/cancel-park":
                session.dismiss_parking()
            elif command == "/quit":
                wake_pause("operator_quit")
                return session.close(argument or "Operator completed the independent Session.")
            elif submitted.command:
                print("Unknown command.")
            else:
                text = safe_text(submitted.text, getattr(session.conversation, "prompt_bytes", MAX_PROMPT_BYTES))
                transcript_label(user_label, 34)
                emit(text, flush=True)
                checkpoint = session.conversation.checkpoint()
                require(not checkpoint or checkpoint["reason"] not in {"operator_cancelled", "cancelled_unconfirmed"},
                        "cancelled_checkpoint", "Inspect /status and use /cancel or /continue before a new prompt.")
                if wake is not None:
                    wake.abandon()
                transcript_label("Assistant", 32)
                if sustained:
                    require(campaign_enabled, "campaign_disabled", "Select a sustained Runtime Policy.")
                    current = getattr(session, "campaign", None)
                    require(current is None or current.status in {"idle", "completed"} or current.reason == "operator_cancelled",
                            "campaign_active", "Use /continue for existing work or /cancel before starting another campaign.")
                    if recovery_copy and recovery_copy[1]:
                        try:
                            tools.verify_sources(())
                            require("wb_exec" in tools.enabled, "working_copy_scope_missing",
                                    "Restore saved working copies in a Scope with a verified execution driver.")
                            fork_saved_copies(session, tools.provider_discovery, *recovery_copy)
                        except (WorkbenchError, OSError):
                            draft = text
                            raise
                        recovery_copy = None
                    session.campaign = Campaign(session, restored=restored)
                    sustained, restored = False, None
                    drive_campaign(message=text)
                else:
                    run_foreground(lambda: session.turn(text, on_event=delta))
                print()
        except (WorkbenchError, UnicodeError, OSError) as error:
            failure = diagnose(error, command if command.startswith("/") and command in
                               {"/status", "/context", "/participants", "/case", "/drop", "/continue", "/limits",
                                "/park", "/cancel-park", "/quit", "/browse", "/find", "/search", "/read", "/load"}
                               else "run_turn", session.id)
            if command == "/continue":
                wake_pause(failure.code)
            if failure.recovery == "restart":
                raise
            report(failure, session=session)
        except KeyboardInterrupt:
            draft = ""
            sustained, restored, recovery_copy = False, None, None
            interrupt()
        finally:
            if not draft:
                editor.discard()
        if session.conversation.pending is not None:
            request = session.conversation.pending.limit_request
            if request is not None:
                emit(f"Limit request: {request['field']} = {request['value']}")
                emit(request["reason"])
                emit("Use /limits approve or /limits decline, then /continue.")
        if session.parking_draft() is not None:
            emit("Parking draft for operator review:")
            emit(session.parking_draft())
            emit("Use /park to save this draft, /park SUMMARY to replace it, or /cancel-park.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--config", required=True, type=Path, help="Explicit local helper and store configuration")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inspect", help="List registered Profiles, Agent Profiles and plugin metadata without invoking a model")
    task_parser = sub.add_parser("recover-task", help="Read a previously saved task checkpoint locally")
    task_parser.add_argument("--profile", required=True)
    task_parser.add_argument("--session", required=True)
    diagnose_parser = sub.add_parser("diagnose", help="Check selected profiles, scope and helper pins without opening a Session")
    diagnose_parser.add_argument("--environment", required=True)
    diagnose_parser.add_argument("--profile", required=True)
    diagnose_parser.add_argument("--agent-profile", required=True)
    diagnose_parser.add_argument("--workbench-scope", required=True)
    diagnose_parser.add_argument("--runtime-policy", metavar="RELATIVE_YAML")
    chat = sub.add_parser("chat", help="Select an existing Profile and begin an independent live conversation")
    chat.add_argument("--environment", required=True)
    chat.add_argument("--profile")
    chat.add_argument("--agent-profile")
    chat.add_argument("--model")
    chat.add_argument("--reasoning", choices=("none", "minimal", "low", "medium", "high", "xhigh"))
    chat.add_argument("--budget-mode", choices=BUDGET_MODES)
    chat.add_argument("--budget-usd", help="Local limit or monitoring reference; optional for provider-managed use")
    chat.add_argument("--input-usd-per-million", required=True)
    chat.add_argument("--cached-input-usd-per-million")
    chat.add_argument("--output-usd-per-million", required=True)
    chat.add_argument("--allow-budget-mode-change", action="store_true", help="Permit local operator mode changes in this Session")
    for field, description in (
        ("model_calls", "Model calls per execution slice"),
        ("tool_calls", "Tool calls per execution slice"),
        ("output_tokens", "Output tokens per model response"),
        ("turn_seconds", "Seconds per execution slice"),
        ("request_bytes", "Local serialized request limit in bytes"),
        ("retained_turns", "Completed conversation turns retained"),
    ):
        lower, upper = LIMIT_RANGES[field]
        permitted = f"{lower}–{upper}" if upper is not None else f"minimum {lower}"
        chat.add_argument("--" + field.replace("_", "-"), type=int,
                          help=f"{description} ({permitted}, built-in default {getattr(Limits, field)})")
    chat.add_argument("--document", action="append", default=[], metavar="RELATIVE_FILE")
    chat.add_argument("--section", action="append", nargs=2, default=[], metavar=("RELATIVE_ORG", "EXACT_HEADING"))
    chat.add_argument("--prime", action="append", default=[], metavar="DOCUMENT_ID",
                      help="Attach an already admitted document ID to the startup instructions")
    chat.add_argument("--share-role", action="store_true", help="Admit the selected Agent Profile's purpose and limits to the model")
    chat.add_argument("--share-plugin-index", action="store_true",
                      help="Admit plugin names, versions and skill names for model-side discovery")
    chat.add_argument("--workbench-scope", metavar="RELATIVE_JSON",
                      help="Select a local wb-agent-runtime scope for discovery, existing tools and isolated proposals")
    chat.add_argument("--record-text", action="store_true", help="Retain local user and assistant text in the Session event log")
    chat.add_argument("--case", help="Allow local inspection of one existing coordination case")
    chat.add_argument("--wake-case-task", metavar="TASK",
                      help="While the terminal is idle, answer bounded diagnostic questions on this granted Case task")
    chat.add_argument("--wake-seconds", type=int, help="Optional foreground case observation deadline")
    chat.add_argument("--wake-rounds", type=int, help="Optional automatic-turn cap")
    chat.add_argument("--wake-workflow", action="store_true",
                      help="Enable scoped proposals and a finite Monitor review on this wake task")
    chat.add_argument("--wake-auto-continue", action="store_true",
                      help="Continue safe wake slices within configured task ceilings")
    chat.add_argument("--handoff", metavar="SESSION_UUID", help="Read a previous handoff locally before opening a new Session")
    chat.add_argument("--task-checkpoint", metavar="SESSION_UUID", help="Load a verified task checkpoint into the editor as an unsubmitted draft")
    chat.add_argument("--runtime-policy", metavar="RELATIVE_YAML")
    chat.add_argument("--runtime-policy-sha256", metavar="SHA256", help="Require the same policy edition as the preflight")
    chat.add_argument("--sustained", action="store_true", help="Arm the first explicitly submitted input as a sustained campaign")
    chat.add_argument("--resume-campaign", metavar="SESSION_UUID", help="Select a prior verified structured campaign for explicit restart")
    args = parser.parse_args(argv)
    stage = "validate_chat_options" if args.command == "chat" else "load_configuration"
    session = None
    try:
        if args.command == "chat":
            limits = {field: getattr(args, field) for field in LIMIT_RANGES
                      if getattr(args, field, None) is not None}
            Limits(**limits)
            require(args.wake_case_task or
                    (args.wake_seconds is None and args.wake_rounds is None and not args.wake_workflow
                     and not args.wake_auto_continue),
                    "wake_task_required", "Select a Case task before setting wake limits.")
            require(not (args.task_checkpoint and args.wake_case_task), "checkpoint_wake_conflict",
                    "Review a recovered task in a foreground Workspace Session.")
            if args.wake_case_task:
                require(sys.stdin.isatty(), "wake_terminal_required", "Wake mode requires a foreground terminal.")
                CaseWake.validate_limits(args.wake_seconds, args.wake_rounds)
            require_editor()
        stage = "load_configuration"
        wb = ApiWorkbench.from_file(args.workspace, args.config)
        if args.command == "recover-task":
            stage = "recover_task_checkpoint"
            show(wb.recover_task_checkpoint(args.profile, args.session))
            return 0
        if args.command == "diagnose":
            stage = "diagnose_runtime"
            policy = load_runtime_policy(wb, args.runtime_policy) if args.runtime_policy else None
            show(wb.diagnose(args.profile, args.agent_profile, environment=args.environment,
                             scope=args.workbench_scope, runtime_policy=policy))
            return 0
        stage = "discover_profiles"
        profiles = sorted(wb.list_profiles())
        roles = wb.list_agent_profiles()
        if args.command == "inspect":
            show({"session_profiles": profiles, "agent_profiles": roles, "plugins": wb.plugins()})
            return 0
        print("Session Profiles:", ", ".join(profiles))
        profile = args.profile or input("Existing Session Profile: ").strip()
        require(profile in profiles, "unknown_profile", "Choose one of the registered Session Profiles.")
        print("Agent Profiles:", ", ".join(role["name"] for role in roles))
        agent = args.agent_profile or input("Existing Agent Profile: ").strip()
        require(agent in {role["name"] for role in roles}, "unknown_agent_profile", "Choose one of the registered Agent Profiles.")
        documents = [(path, None) for path in args.document] + args.section
        policy = load_runtime_policy(wb, args.runtime_policy) if args.runtime_policy else None
        if policy is not None:
            require(args.runtime_policy_sha256 in {None, policy.pin} and args.model in {None, policy.model}
                    and args.reasoning is None and not limits and args.budget_mode in {None, policy.budget_mode},
                    "runtime_policy_conflict", "The selected YAML edition owns the model and launch settings.")
            require(args.wake_case_task is None, "runtime_policy_conflict", "Use the Workspace campaign with its authorized Case reception.")
        require(not (args.sustained or args.resume_campaign) or (policy is not None and policy.mode == "sustained-agentic"),
                "campaign_disabled", "Select a sustained Runtime Policy.")
        require(not (args.resume_campaign and args.task_checkpoint) and (policy is not None or args.model is not None),
                "runtime_policy_conflict", "Select one prior state source and an explicit model or Runtime Policy.")
        model = policy.model if policy else args.model
        usd = args.budget_usd
        if policy is not None and usd is None:
            usd = policy.amount("session_usd")
        if policy is not None and args.budget_usd is not None:
            ceiling = policy.amount("session_usd")
            campaign_ceiling = policy.amount("campaign_usd")
            require(ceiling is not None or campaign_ceiling is not None, "runtime_policy_conflict", "The selected policy has no local budget.")
            candidate = money(args.budget_usd)
            require(all(candidate <= amount for amount in (ceiling, campaign_ceiling) if amount is not None),
                    "runtime_policy_conflict", "The launch budget exceeds the selected policy.")
        budget = Budget(usd, args.input_usd_per_million, args.output_usd_per_million,
                        cached_input_per_million=args.cached_input_usd_per_million,
                        mode=policy.budget_mode if policy else args.budget_mode or "enforced",
                        operator_mode_change=policy.live_settings if policy else args.allow_budget_mode_change)
        if args.handoff:
            stage = "recover_handoff"
            emit(wb.recover_handoff(profile, args.handoff))
        draft = ""
        recovery_copy = None
        if args.task_checkpoint:
            stage = "recover_task_checkpoint"
            checkpoint = wb.recover_task_checkpoint(profile, args.task_checkpoint)
            draft = ("Resume the selected task from the following verified local checkpoint. Reconcile its evidence "
                     "and continue from the recorded next action. Any restored working files are new Session-owned copies.\n\n"
                     + json.dumps(checkpoint, ensure_ascii=False, indent=2))
            recovery_copy = (args.task_checkpoint, checkpoint.get("workdirs", []))
        recovered = None
        if args.resume_campaign:
            stage = "recover_campaign"
            directory = wb._recovery_directory(profile, args.resume_campaign)
            recovered = recover_campaign(SimpleNamespace(wb=wb, profile=profile), directory)
            draft = f"Resume the reviewed campaign {recovered.id}. Objective: {recovered.objective}"
            try:
                saved = wb.recover_task_checkpoint(profile, args.resume_campaign)
            except WorkbenchError as error:
                if error.code != "checkpoint_unavailable":
                    raise
            else:
                recovery_copy = (args.resume_campaign, saved.get("workdirs", []))
        stage = "preflight_context"
        wb.preflight_context(args.workbench_scope, agent, sections=bool(args.section))
        stage = "connect_sdk"
        with openai_client(args.environment) as client:
            stage = "open_session"
            session = wb.open_session(profile, profile, environment=args.environment,
                                      record_text=args.record_text)
            previous = Path.cwd()
            try:
                stage = "activate_agent"
                session.activate_agent(agent, client=client, model=model, budget=budget,
                                       documents=documents, limits=limits, reasoning=args.reasoning,
                                       share_role=args.share_role, share_plugins=args.share_plugin_index,
                                       initial=args.prime, workbench_scope=args.workbench_scope, runtime_policy=policy)
                os.chdir(session.directory)
                try:
                    session.observe()
                except WorkbenchError as error:
                    report(diagnose(error, "observe_process", session.id), session=session)
                stage = "interactive_session"
                show(session.status())
                wake = (CaseWake(session, args.wake_case_task, seconds=args.wake_seconds,
                                 rounds=args.wake_rounds, workflow=args.wake_workflow,
                                 auto_continue=args.wake_auto_continue)
                        if args.wake_case_task else None)
                handoff = interact(session, args.case, wake=wake, initial_draft=draft,
                                   sustained=args.sustained or bool(recovered) or bool(
                                       args.task_checkpoint and policy and policy.mode == "sustained-agentic"),
                                   restored=recovered, recovery_copy=recovery_copy)
                emit(f"Saved handoff: {handoff}")
                return 0
            finally:
                os.chdir(previous)
    except WorkbenchError as error:
        resource = "chat options" if stage == "validate_chat_options" else str(args.config)
        report(diagnose(error, stage, resource, recovery="restart"), session=session, exiting=True)
    except (EOFError, KeyboardInterrupt):
        return 130
    except Exception as error:
        report(diagnose(error, stage, str(args.config), recovery="restart",
                        action="Inspect the selected resource and retained Session records before relaunching."),
               session=session, exiting=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
