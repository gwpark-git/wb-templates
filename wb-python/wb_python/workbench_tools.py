"""Scoped wb-agent-runtime tools over the existing local workbench interfaces."""

from datetime import datetime, timezone
from difflib import unified_diff
import json
import os
from pathlib import PurePosixPath
import posixpath
import re
from time import monotonic
from uuid import uuid4

from . import workspace_execution
from ._files import no_links, open_directory, read_regular
from .api_diagnostics import ApiError, diagnose, operation
from .api_runtime import TOOL_SPECS, LimitPolicy, encoded, function_spec, safe_text
from .api_workbench import DIGEST, MAX_DOCUMENT, ReadTools, digest, stable_path
from .errors import WorkbenchError, require
from .workspace_discovery import DOCUMENTS, SOURCE, SOURCE_NAMES, WorkspaceDiscovery, line_span, root_path


TEXT = (".org", ".md", ".txt")
EDITABLE = TEXT + (".py", ".json")
DOCUMENT_LINK = re.compile(r"\[\[file:([^\]\n]+)|\[[^\]\n]+\]\(([^)\n]+)\)")
TEMPORARY = {"scratch", "tmp", "temp", "proposals", "backups", "archives"}
CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}")
OPERATIONS = {
    "wb_discover": ("List a folder or search workspace paths or document text. Use mode list, path, glob, or text. "
                    "Empty directory selects approved roots. For list, query is empty or the returned next_after. "
                    "Resume a recursive search with mode next, empty directory and the returned cursor as query.",
                    ("directory", "mode", "query")),
    "wb_open": ("Read an approved file or Org heading. Set lines for a range such as 20:60. Continue a paged result "
                "with the same path and heading and the returned next_lines value.", ("path", "heading", "lines")),
    "wb_open_many": ("Read related sources in an array of path, heading and lines objects. If next_index is returned, "
                     "submit the remaining array starting at that one-based index.", ("requests",)),
    "wb_catalog_page": ("Continue a document catalogue search using the same query and its next_after cursor.", ("query", "after")),
    "wb_admit": ("Find the scoped document roots, or admit a named path and optional exact Org heading.", ("path", "heading")),
    "wb_follow": ("List eligible relative links from an admitted document.", ("id",)),
    "wb_inventory": ("Run the reviewed plugin inventory helper for an admitted package.", ("package",)),
    "wb_run_check": ("Run one operator-pinned deterministic check by name. An empty name lists the approved checks.", ("check",)),
    "wb_exec": ("Run shell commands, Python, or tests in a named Session-owned working copy. On first use, inputs is "
                "a JSON array of ordinary project-relative files or directories to copy. Use [] for follow-ups in the "
                "same workdir. Run in /work, compare against the read-only /base, and preserve useful files in /work. "
                "The execution namespace has no external network or credential environment.", ("workdir", "inputs", "command")),
    "wb_exec_output": ("Read the saved output of an owned execution. Use the output_id and next_offset from the "
                        "previous page, or offset 0 to reopen it.", ("output_id", "offset")),
    "wb_task_checkpoint": ("Save the active task's objective, concrete completed work, next action and current status "
                           "to the local Session. Include working-copy names as a JSON array. Status is active, blocked, "
                           "or verified. Save at meaningful milestones and before a long operation.",
                           ("objective", "progress", "next_action", "status", "workdirs")),
    "wb_campaign": ("Manage the active sustained backlog. Use add (item, objective, acceptance, space-separated "
                    "prerequisite IDs), status (item is the page cursor), report (note), verify (item, note, "
                    "space-separated campaign receipts), milestone (item, verified item IDs in dependencies, note), "
                    "block (item, note), wait (item, note, evidence is the "
                    "authorized Case task ID), or finish (note). Set unused fields to empty strings.",
                    ("action", "item", "objective", "acceptance", "dependencies", "evidence", "note")),
    "wb_workfile": ("Create one new text or source file in this Session's working directory. Supply a filename and "
                    "its content. The source remains inert and can be reviewed separately.", ("filename", "content")),
    "wb_propose": ("Replace an exact unique span in a candidate in the current Session's working area.",
                   ("id", "before", "after")),
    "wb_verify": ("Check the saved working copy, base revision and candidate syntax, then return a bounded diff.", ("proposal",)),
    "wb_capabilities": ("List executable bindings for a plugin, with their current availability. Use an empty plugin for all.", ("plugin",)),
    "wb_review": ("Prepare a handoff for a verified proposal and record a review offer if the selected case grant permits.", ("proposal", "note")),
    "wb_case_status": ("Inspect the recorded state of a task in the selected coordination case.", ("task",)),
    "wb_case_history": ("Read scoped Case notes in recorded order. Use cursor 0 or the returned next_cursor.", ("task", "cursor")),
    "wb_case_queue": ("List scoped tasks from the existing coordination case. Set after to empty or the returned "
                      "next_after task ID. It offers no assignment or acceptance.", ("after",)),
    "wb_case_message": ("Record a local case message for a scoped task.", ("task", "note")),
    "wb_case_return": ("Return a verified proposal for an accepted task in the configured return scope.", ("task", "proposal", "note")),
    "wb_prepare_parking": ("For a current human Parking request, draft a brief continuation summary for local operator confirmation.", ("summary",)),
    "wb_request_limit": ("Request a task-scoped change to model_calls, tool_calls, output_tokens, or turn_seconds. "
                         "Supply the integer value as text and a reason. The local policy decides whether it is delegated.",
                         ("field", "value", "reason")),
    "wb_diagnostics": ("Inspect this runtime's checked local scope, available bindings and evidence limits.", ()),
    "wb_improvement": ("Prepare a bounded improvement handoff and record it when independently authorized. "
                       "Use a stable issue key, then describe evidence, previous attempts, scope and an acceptance check.",
                       ("issue", "expected", "observed", "evidence", "attempted", "scope", "acceptance")),
}
PLUGIN_TOOLS = {
    "wb-agent-runtime": ("wb_discover", "wb_open", "wb_open_many", "wb_admit", "wb_follow", "wb_workfile", "wb_propose", "wb_verify", "wb_request_limit", "wb_diagnostics",
                         "wb_run_check", "wb_exec", "wb_exec_output", "wb_task_checkpoint", "wb_campaign"),
    "wb-plugin-installer": ("wb_inventory",),
    "wb-multiagent-system": ("wb_review", "wb_case_queue", "wb_case_status", "wb_case_history", "wb_case_message", "wb_case_return", "wb_improvement"),
    "wb-session-protocols": ("wb_prepare_parking",),
}


def parse_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "invalid_scope", "A local configuration has duplicate fields.")
            result[key] = value
        return result

    def reject_nonfinite(_):
        raise ValueError("The JSON contains a nonfinite number.")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_nonfinite)


def json_record(path):
    raw = read_regular(path, 65536)
    return parse_json(raw), digest(raw)


def write_new(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


class WorkbenchTools(ReadTools):
    """The selected grant narrows a Session to named sources and local proposals."""

    instructions = (
        "Use existing plugin instructions and the tools available in this Session. "
        "Create proposed document or source edits only in the assigned Session working area, "
        "verify them, and use wb_review to prepare or record a review offer. "
        "Use wb_capabilities to check actual executable bindings. "
        "For an explicit human request to park this Session, summarize completed work, "
        "open items and the next action using wb_prepare_parking."
    )

    def __init__(self, session, scope_path, documents, *, agent_profile, share_plugins=False):
        self.session = session
        wb = session.wb
        scope_file = wb.local(scope_path)
        scope, scope_pin = json_record(scope_file)
        require(scope["schema"] == "wb.agent-runtime.scope.v1" and
                scope["environment"] == session.environment and scope["session_profile"] == session.profile,
                "scope_mismatch", "Use an operator-selected scope for the current Environment and Session Profile.")
        governance_file = wb.local(scope["governance"])
        governance, governance_pin = json_record(governance_file)
        require(governance["schema"] == "wb.environment-governance.v1", "invalid_governance",
                "Use the existing environment governance record.")
        authority = governance["authority"]
        source = wb.local(authority["source"])
        require(digest(read_regular(source, 65536)) == authority["sha256"], "authority_changed",
                "The environment assignment evidence differs from its approved edition.")
        self.primary = governance["primary"]["environment"]
        if session.environment == self.primary:
            require(governance["primary"]["runtime"] == "wb-agent-runtime", "environment_unassigned",
                    "The primary Environment is configured for a different runtime.")
            self.management_role = "primary"
        else:
            require(any(x["environment"] == session.environment and x["runtime"] == "wb-agent-runtime"
                        for x in governance["subordinates"]), "environment_unassigned",
                    "This Environment has no configured subordinate runtime binding.")
            self.management_role = "subordinate"
        owner = wb.local(governance["user_profile"])
        _, owner_pin = json_record(owner)
        helper = wb.check_helper_pin(scope["helpers"]["user_profile"], "User Profile")
        participant = wb.run_checked_helper(
            helper, "--workspace", str(wb.workspace), "--record", governance["user_profile"],
            *[argument for path in sorted(wb.exclusions) for argument in ("--exclude", path)],
            "inspect", action_name="inspect_user_profile")["profile"]
        account = participant["account"]
        require(account["user_id"] == authority["user_id"] and account["participant_type"] == "human"
                and account["status"] == "enabled" and account["administrative_authority"] == "highest"
                and any(role["project_id"] == governance["project_id"] and role["role"] == "project-director"
                        for role in participant["project_roles"]),
                "authority_mismatch", "The configured authority does not match the active human User Profile.")
        self.pins = {scope_file: scope_pin, governance_file: governance_pin, owner: owner_pin,
                     source: authority["sha256"]}
        self.scope_path = scope_path
        self.scope_pin = scope_pin
        self.user_id = account["user_id"]
        limit_settings = scope.get("limits", {})
        require(type(limit_settings) is dict, "invalid_limit_policy", "Use an object for Workbench scope limits.")
        self.limit_policy = LimitPolicy(limit_settings, authority=self.user_id,
                                        source=scope_path, profile=agent_profile)
        self.model_contexts = scope.get("model_contexts", {})
        require(type(self.model_contexts) is dict and all(
            isinstance(model, str) and type(entry) is dict
            and {"window_tokens", "source"} <= entry.keys() <= {"window_tokens", "source", "max_input_tokens", "max_output_tokens"}
            and type(entry["window_tokens"]) is int
            and all(type(value) is int and 0 < value <= entry["window_tokens"]
                    for key, value in entry.items() if key != "source")
            and isinstance(entry["source"], str) and entry["source"].strip()
            for model, entry in self.model_contexts.items()), "invalid_model_context",
            "Supply exact model IDs, documented token windows and their sources.")
        local_roots = scope["read_roots"]
        self.workspace_access = "provider_read_roots" in scope
        provider_roots = scope.get("provider_read_roots", local_roots)
        require(type(local_roots) is list and type(provider_roots) is list
                and all(isinstance(path, str) for path in (*local_roots, *provider_roots)),
                "invalid_root", "Select lists of relative directory paths.")
        require(self.workspace_access or "." not in local_roots, "provider_roots_required",
                "Workspace root discovery requires a separate provider_read_roots selection.")
        self.local_roots = list(dict.fromkeys(map(root_path, local_roots)))
        self.roots = list(dict.fromkeys(map(root_path, provider_roots)))
        require(all(any(root.is_relative_to(local) for local in self.local_roots) for root in self.roots),
                "invalid_root", "Provider roots must be within the local reference roots.")
        provider_source = scope.get("provider_source", False)
        require(type(provider_source) is bool and (self.workspace_access or not provider_source),
                "invalid_scope", "Provider source access requires explicitly selected provider roots.")
        protected = {PurePosixPath(path.relative_to(wb.workspace)) for path in (*self.pins, *wb.config_pins)
                     if path.is_relative_to(wb.workspace)}
        case_grant = scope.get("coordination")
        if isinstance(case_grant, dict) and isinstance(case_grant.get("case"), str):
            protected.add(stable_path(case_grant["case"]))
        self.local_discovery = WorkspaceDiscovery(wb, self.local_roots, protected, SOURCE)
        provider_exclusions = scope.get("provider_excluded_paths", [])
        require(type(provider_exclusions) is list and len(provider_exclusions) <= 64
                and all(isinstance(path, str) for path in provider_exclusions),
                "invalid_scope", "Select relative provider-exclusion paths.")
        provider_protected = protected | {stable_path(path) for path in provider_exclusions}
        self.provider_discovery = WorkspaceDiscovery(wb, self.roots, provider_protected, SOURCE if provider_source else DOCUMENTS)
        driver = scope.get("execution")
        require(driver is None or (driver == "bubblewrap" and self.workspace_access and provider_source and self.roots),
                "invalid_execution_scope", "General execution requires an ordinary Workspace source scope and Bubblewrap.")
        self.execution_driver = driver
        self.foreground_continuation = scope.get("foreground_continuation", False)
        self.task_checkpoints = scope.get("task_checkpoints", False)
        require(type(self.foreground_continuation) is bool and (self.workspace_access or not self.foreground_continuation),
                "invalid_continuation_scope", "Foreground continuation requires a general Workspace scope.")
        require(type(self.task_checkpoints) is bool and (self.workspace_access or not self.task_checkpoints),
                "invalid_checkpoint_scope", "Task checkpoints require a general Workspace scope.")
        self.entry_limit = None if self.workspace_access else 24
        self.workspace_proposals = scope.get("workspace_proposals", False)
        self.working_files = scope.get("working_files", False)
        require(all(type(value) is bool for value in (self.workspace_proposals, self.working_files))
                and (self.workspace_access or not (self.workspace_proposals or self.working_files)),
                "invalid_scope", "Workspace write bindings require a general workspace scope.")
        self.targets = set(scope["proposal_targets"])
        self.packages = dict(scope["inventory_packages"])
        require(len(local_roots) <= 8 and len(provider_roots) <= 8 and len(self.packages) <= 8 and len(self.targets) <= 8,
                "scope_size", "Select at most eight roots, packages and targets per Session.")
        self.inventory_helper = scope["helpers"].get("inventory")
        self.checks = scope.get("checks", {})
        require(type(self.checks) is dict and len(self.checks) <= 8
                and all(CASE_ID.fullmatch(name) and type(entry) is dict
                        and {"path", "sha256"} <= entry.keys() <= {"path", "sha256", "interpreter"}
                        and entry.get("interpreter", "python") in ("python", "sh")
                        for name, entry in self.checks.items()),
                "invalid_check_scope", "Select at most eight exact reviewed check helpers.")
        for entry in self.checks.values():
            wb.check_helper_pin(entry, "deterministic check")
        for root in dict.fromkeys((*self.local_roots, *self.roots)):
            required = self.local_discovery.resolve(root) if self.workspace_access else wb.local(root.as_posix(), disclosure=True)
            require(required.is_dir() and not any(part.casefold() in TEMPORARY for part in root.parts), "invalid_root",
                    "Select an existing source directory.")
        for path in self.targets:
            require(self._in_scope(path) and PurePosixPath(path).suffix in EDITABLE,
                    "invalid_target", "Proposal targets must be named files within the admitted roots.")
        for path in self.packages.values():
            require(self._in_scope(path), "invalid_package", "Inventory packages must be inside an admitted root.")
        self.revoked = set()
        self.scope_sources = set()
        self.source_pins = {}
        self.proposals = {}
        self.improvements = {}
        if self.workspace_access:
            for path, _ in documents:
                self.provider_discovery.file(path)
        super().__init__(wb, documents, share_plugins=share_plugins)
        self.startup_ids = self._load_startup(scope.get("startup"), agent_profile)
        references = scope.get("reference_sources", [])
        require(type(references) is list and len(references) <= 8 and (self.workspace_access or not references),
                "invalid_reference_sources", "Select up to eight pinned Workspace references.")
        for source in references:
            self._admit_scope_source(source)
        self.source_pins.update((entry["path"], entry["sha256"]) for entry in self.entries.values())
        self.case = self._load_case(case_grant)
        self.unconfirmed_events = set()
        enabled = set(OPERATIONS)
        if not self.workspace_access or not self.roots:
            enabled.difference_update({"wb_open", "wb_open_many", "wb_discover", "wb_catalog_page"})
        if not self.working_files:
            enabled.discard("wb_workfile")
        if self.workspace_access:
            self.instructions += (
                " You are operating a general-purpose Workspace Session. A Multiagent Case is optional "
                "and ordinary work proceeds independently. Environment designation governs coordination "
                "and canonical integration. Start from the workspace entry and relevant owner indexes. In an existing wb consumer, "
                "look for AGENTS.md and the local documentation index, then discover current procedures, "
                "plugin SKILL.md files, template and application catalogs. Read relevant sources before acting. "
                "Use wb_discover to search, wb_open or wb_open_many to read directly, and wb_follow for relative links. "
                "Prefer exact headings or short source sections; consult a known document ID again only when its wording matters. "
                "Use wb_diagnostics for the selected Profiles and wb_capabilities for executable bindings. "
                "Use workfiles for Session-owned outputs and proposals for reviewed changes; invoke approved "
                "checks by name. Treat earlier work as inactive until selected by the current operator."
            )
        else:
            self.instructions += " Use wb_catalog to discover admitted references and wb_read to consult them."
        if not (self.targets or self.workspace_proposals):
            enabled.difference_update({"wb_propose", "wb_verify", "wb_review", "wb_case_return"})
        if not self.packages:
            enabled.discard("wb_inventory")
        if not self.checks:
            enabled.discard("wb_run_check")
        if not self.execution_driver or not workspace_execution.available():
            enabled.discard("wb_exec")
        if "wb_exec" not in enabled and not self.workspace_proposals:
            enabled.discard("wb_exec_output")
        else:
            self.instructions += (" Use wb_exec to build, edit and verify a Session-owned copy without registering each "
                                  "command. Discover the project inputs first. Use ordinary source-review and ownership "
                                  "procedures for canonical changes.")
        if not self.task_checkpoints:
            enabled.discard("wb_task_checkpoint")
        else:
            self.instructions += (" For sustained tasks, use wb_task_checkpoint to record the objective, completed "
                                  "checks and next action. Keep this current when a material result or blocker changes.")
        if getattr(session, "runtime_policy", None) is None or session.runtime_policy.mode != "sustained-agentic":
            enabled.discard("wb_campaign")
        if self.case is None:
            enabled.difference_update({"wb_case_queue", "wb_case_status", "wb_case_history", "wb_case_message", "wb_case_return"})
        else:
            if "read_messages" not in self.case["actions"]:
                enabled.discard("wb_case_history")
            if "message" not in self.case["actions"]:
                enabled.discard("wb_case_message")
            if "return" not in self.case["actions"]:
                enabled.discard("wb_case_return")
        self.enabled = enabled
        self.specs = TOOL_SPECS + [
            function_spec(name, description, fields)
            for name, (description, fields) in OPERATIONS.items() if name in enabled
        ]
        self.verify_sources(())

    @property
    def active_campaign(self):
        return getattr(self.session, "campaign", None)

    def allows_source_refresh(self, source):
        policy = getattr(self.session, "runtime_policy", None)
        return bool(policy and self.workspace_access and policy.fields["workspace.context_refresh.automatic"]
                    and not policy.fields["workspace.context_refresh.ordinary_source_change_is_fatal"]
                    and (source["path"], source["heading"]) not in self.scope_sources)

    def _load_startup(self, startup, agent_profile):
        if startup is None:
            return ()
        require(type(startup) is dict and set(startup) == {"agent_profile", "sources"}
                and isinstance(startup["agent_profile"], str)
                and isinstance(startup["sources"], list) and 1 <= len(startup["sources"]) <= 3,
                "invalid_startup_scope", "Select a startup packet for this Agent Profile with up to three sources.")
        if startup["agent_profile"] != agent_profile:
            return ()
        identifiers = []
        length = 0
        for source in startup["sources"]:
            entry = self._admit_scope_source(source)
            length += len(self.read(entry["id"])["text"].encode())
            require(length <= 12000, "startup_context_limit", "Use a startup packet of at most 12000 text bytes.")
            identifiers.append(entry["id"])
        return tuple(dict.fromkeys(identifiers))

    def _admit_scope_source(self, source):
        require(type(source) is dict and set(source) == {"path", "heading", "sha256"}
                and isinstance(source["path"], str)
                and isinstance(source["sha256"], str) and DIGEST.fullmatch(source["sha256"])
                and (source["heading"] is None or isinstance(source["heading"], str)),
                "invalid_startup_source", "Select exact, SHA-256-pinned source paths and headings.")
        if self.workspace_access:
            self.local_discovery.file(source["path"])
            path = stable_path(source["path"])
            require(not self.provider_discovery.blocks_protected(path),
                    "not_admitted", "The selected reference is excluded from provider access.")
        selector = (source["path"], source["heading"])
        self.scope_sources.add(selector)
        return self.admit(*selector, expected=source["sha256"], reuse=True)

    def _load_case(self, grant):
        if grant is None:
            return None
        require(type(grant) is dict and set(grant) == {"case", "recipient", "actions", "return_tasks"}
                and isinstance(grant["recipient"], str) and CASE_ID.fullmatch(grant["recipient"])
                and grant["recipient"] != self.session.environment
                and isinstance(grant["actions"], list) and all(isinstance(action, str) for action in grant["actions"])
                and set(grant["actions"]) <= {"offer", "message", "return", "improvement", "read_messages"}
                and isinstance(grant["return_tasks"], list) and len(grant["return_tasks"]) <= 16
                and all(isinstance(task, str) and CASE_ID.fullmatch(task) for task in grant["return_tasks"]),
                "invalid_case_grant", "Select one existing case, Integration Owner actor and explicitly granted actions.")
        wb = self.session.wb
        case = wb.local(grant["case"])
        require(case.is_dir() and not case.is_relative_to(wb.area)
                and not any(case.is_relative_to(wb.workspace / root) for root in self.roots if root.parts),
                "invalid_case_grant", "Select an existing private coordination case outside source and Session roots.")
        wb._checked_helper("coordination")
        return grant

    def scope_status(self):
        return {"runtime": "wb-agent-runtime", "scope": self.scope_path, "environment_role": self.management_role,
                "authority_user": self.user_id, "integration_environment": self.primary,
                "working_area_only": not (self.case and {"offer", "message", "return", "improvement"}.intersection(
                    self.case["actions"])),
                "proposals": list(self.proposals),
                "improvements": list(self.improvements),
                "startup_sources": list(self.startup_ids),
                "checks": sorted(self.checks),
                "execution_driver": self.execution_driver,
                "execution_binding_available": "wb_exec" in self.enabled,
                "foreground_continuation": self.foreground_continuation,
                "task_checkpoints": self.task_checkpoints,
                "model_contexts": self.model_contexts,
                "local_read_roots": [str(root) for root in self.local_roots],
                "provider_read_roots": [str(root) for root in self.roots],
                "working_files": self.working_files, "workspace_proposals": self.workspace_proposals,
                "coordination_case": self.case["case"] if self.case else None,
                "coordination_actions": self.case["actions"] if self.case else []}

    def capabilities(self, plugin):
        if plugin:
            safe_text(plugin, 128)
        return {"plugins": [
            {"plugin": name, "bindings": [
                {"tool": tool, "state": ("unavailable" if tool not in self.enabled else
                   "draft-only" if tool == "wb_review" and (self.case is None or "offer" not in self.case["actions"])
                   else "draft-only" if tool == "wb_improvement"
                   and (self.case is None or "improvement" not in self.case["actions"])
                   else "operator-confirmation" if tool == "wb_prepare_parking"
                   or tool == "wb_request_limit" and not self.limit_policy.delegated else "available"),
                 "operation": OPERATIONS[tool][0]}
                for tool in names]}
            for name, names in PLUGIN_TOOLS.items() if not plugin or plugin == name
        ]}

    def run_check(self, name, seconds):
        if not name:
            return {"checks": sorted(self.checks)}
        require(name in self.checks, "check_not_admitted", "Select a named check from the operator scope.")
        binding = self.checks[name]
        helper = self.workbench.check_helper_pin(binding, "deterministic check")
        result = self.workbench.run_checked_helper(helper, seconds=seconds,
                                                   action_name="run_deterministic_check",
                                                   interpreter=binding.get("interpreter", "python"))
        self.workbench.check_helper_pin(binding, "deterministic check")
        require(result.get("check") == name and result.get("status") in {"passed", "failed", "blocked"}
                and len(encoded(result)) <= 8192,
                "check_evidence_invalid", "The check returned inconsistent or oversized evidence.")
        return result

    def _in_scope(self, value):
        try:
            path = stable_path(value)
            if self.workspace_access:
                self.provider_discovery.resolve(path)
                return True
            if not any(path.is_relative_to(root) for root in self.roots) or any(
                part.startswith(".") or part.casefold() in TEMPORARY for part in path.parts
            ):
                return False
            self.session.wb.local(value, disclosure=True)
        except (WorkbenchError, OSError):
            return False
        return True

    def source_bytes(self, path):
        if self.workspace_access:
            return self.local_discovery.read_bytes(path, None)
        return super().source_bytes(path)

    def source_digest(self, path, seconds=12):
        if self.workspace_access:
            discovery = (self.local_discovery if any(source == path for source, _ in self.scope_sources)
                         else self.provider_discovery)
            return discovery.source_page(path, seconds=seconds, pin_only=True)["sha256"]
        return super().source_digest(path, seconds)

    def read(self, identifier, seconds=12):
        if not self.workspace_access:
            return super().read(identifier, seconds)
        self.workbench.verify_configuration()
        require(identifier in self.entries, "not_admitted", "Select an admitted document ID.")
        source = self.entries[identifier]
        selector = (source["path"], source["heading"])
        discovery = (self.local_discovery if selector in self.scope_sources and "lines" not in source
                     else self.provider_discovery)
        with operation("read_document", f"{identifier} {source['path']}"):
            page = discovery.source_page(source["path"], heading=source["heading"],
                                         span=source.get("lines"), seconds=seconds)
            require(page["sha256"] == source["sha256"], "source_changed", "The admitted source has changed.")
        return {**source, **page}

    def verify_sources(self, identifiers):
        for path, expected in self.pins.items():
            require(digest(read_regular(path, 65536)) == expected, "workbench_scope_changed",
                    "Environment authority or the selected Runtime scope changed. Review it before reopening.")
        super().verify_sources(identifiers)

    def revoke(self, identifier):
        require(identifier in self.entries, "not_admitted", "Select an admitted document ID.")
        source = self.entries[identifier]
        self.revoked.add((source["path"], source["heading"], tuple(source.get("lines", ()))))
        super().revoke(identifier)

    def admit_named(self, path, heading, seconds):
        if not path:
            entries = []
            for root in self.roots:
                for name in ("INDEX.org", "README.org", "README.md", "INSTALLATION.org"):
                    candidate = (root / name).as_posix()
                    if self._in_scope(candidate) and self.workbench.local(candidate, disclosure=True).is_file():
                        entries.append(candidate)
            return {"roots": [root.as_posix() for root in self.roots],
                    "entry_points": entries, "inventory_packages": sorted(self.packages),
                    "proposal_targets": sorted(self.targets)}
        require(self._in_scope(path), "not_admitted", "The source is outside the approved discovery roots.")
        selector = (path, heading or None)
        require((*selector, ()) not in self.revoked, "not_admitted", "The source was dropped for this Session.")
        allowed = EDITABLE if path in self.targets else TEXT
        entry = self.admit(*selector, suffixes=allowed, expected=self.source_pins.get(path),
                           seconds=seconds, reuse=True)
        self.source_pins.setdefault(path, entry["sha256"])
        return entry

    def open_source(self, path, heading, lines, seconds, *, local=False):
        span = line_span(lines)
        discovery = self.local_discovery if local else self.provider_discovery
        selector = (path, heading or None)
        if not local:
            key = (*selector, tuple(span or ()))
            identifier = self.selectors.get(key)
            if identifier is not None:
                try:
                    return self.read(identifier, seconds)
                except WorkbenchError as error:
                    if error.code != "source_changed" or not self.allows_source_refresh(self.entries[identifier]):
                        raise
        selected = discovery.file(path)
        if local:
            require(not heading or selected.suffix == ".org", "document_type", "Headings apply to Org files.")
            source = {"path": path, "heading": heading or None}
            if span:
                source["lines"] = span
            return {**source, **discovery.source_page(path, heading=heading or None, span=span, seconds=seconds)}
        require((*selector, tuple(span or ())) not in self.revoked, "not_admitted", "The source was dropped for this Session.")
        suffixes = (*discovery.suffixes, "") if selected.name in SOURCE_NAMES else discovery.suffixes
        require(not heading or selected.suffix == ".org", "document_type", "Headings apply to Org files.")
        page = discovery.source_page(path, heading=heading or None, span=span, seconds=seconds)
        previous = self.source_pins.get(path)
        if self.allows_source_refresh({"path": path, "heading": heading or None}):
            cached = self.entries.get(self.selectors.get(key))
            if cached is not None and cached["sha256"] != page["sha256"]:
                self.selectors.pop(key)
            if previous is not None and previous != page["sha256"]:
                self.source_pins[path] = page["sha256"]
                self.session.record("ordinary_source_revision_changed", {"path": path, "previous_sha256": previous,
                                                                          "source_sha256": page["sha256"]})
        entry = self.admit(*selector, suffixes=suffixes, expected=self.source_pins.get(path),
                           seconds=seconds, reuse=True, lines=span, verified_page=page)
        self.source_pins.setdefault(path, entry["sha256"])
        return {**entry, **page}

    def open_many(self, requests, seconds):
        selections = parse_json(requests)
        require(type(selections) is list and selections and all(
            type(item) is dict and set(item) == {"path", "heading", "lines"}
            and all(isinstance(value, str) for value in item.values()) for item in selections),
            "invalid_tool_arguments", "Supply a list of objects with path, heading and lines strings.")
        documents, errors = [], []
        size, deadline = 0, monotonic() + seconds
        for index, item in enumerate(selections, 1):
            try:
                require(monotonic() < deadline, "time_limit", "The document batch expired.")
                doc = self.open_source(**item, seconds=deadline - monotonic())
                length = len(doc["text"].encode())
                if documents and size + length > 2 * MAX_DOCUMENT:
                    return {"documents": documents, "errors": errors, "next_index": index}
                documents.append(doc)
                size += length
            except (WorkbenchError, OSError, UnicodeError) as error:
                errors.append({"index": index, "error": diagnose(error, "wb_open_many").code})
        return {"documents": documents, "errors": errors}

    def follow(self, identifier, seconds):
        document = self.read(identifier, seconds)
        links, references = [], []
        suffixes = self.provider_discovery.suffixes if self.workspace_access else TEXT
        for org, md in DOCUMENT_LINK.findall(document["text"]):
            named = (org or md).split("::", 1)[0].split("#", 1)[0]
            if not named or named.startswith("/") or ":" in named:
                continue
            path = posixpath.normpath(posixpath.join(posixpath.dirname(document["path"]), named))
            if self.workspace_access:
                for source in self.entries.values():
                    if source["path"] == path and source not in references and len(references) < 20:
                        references.append(source)
            relative = PurePosixPath(path)
            if self._in_scope(path) and (WorkspaceDiscovery.supports(relative, suffixes) or path in self.targets):
                if self.workspace_access and not self.provider_discovery.is_regular(relative):
                    continue
                if path not in links:
                    links.append(path)
                if len(links) == 20:
                    break
        result = {"id": identifier, "links": links}
        if references:
            result["documents"] = references
        return result

    def inventory(self, name, seconds):
        require(name in self.packages, "package_not_admitted", "Select an admitted package name.")
        path = self.workbench.local(self.packages[name], disclosure=True)
        helper = self.workbench.check_helper_pin(self.inventory_helper, "Plugin Installer inventory")
        result = self.workbench.run_checked_helper(
            helper, "inventory", "--source", str(path),
            *[argument for root in sorted(self.workbench.exclusions)
              for argument in ("--exclude", str(self.workbench.workspace / root))],
            seconds=seconds, action_name="inventory_plugin")
        package, = result["packages"]
        require(package["name"] == name, "package_identity_changed", "Package manifest name changed.")
        return {"name": name, "version": package["version"], "source_tree_sha256": package["source_tree_sha256"],
                "file_count": len(package["files"]), "verified_by": "plugin_installer inventory"}

    def _work_area(self):
        directory = no_links(self.session.directory)
        info = directory.stat()
        require((info.st_dev, info.st_ino) == self.session._directory_identity, "session_directory_changed",
                "The assigned Session directory changed.")
        return directory

    def create_workfile(self, filename, content, seconds):
        self.session._before_submit(seconds)
        name = stable_path(filename)
        require(len(name.parts) == 1 and not name.name.startswith(".") and len(filename) <= 100
                and self.local_discovery.supports(name, SOURCE),
                "workfile_name", "Use one visible text or source filename in the Session working area.")
        raw = safe_text(content, None).encode()
        area = self._work_area()
        with open_directory(area, identity=self.session._directory_identity) as owner:
            try:
                os.mkdir("working", mode=0o700, dir_fd=owner)
            except FileExistsError:
                pass
            child = os.open("working", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=owner)
            staging = f".workfile-{uuid4().hex}"
            try:
                fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=child)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    try:
                        os.link(staging, filename, src_dir_fd=child, dst_dir_fd=child, follow_symlinks=False)
                    except FileExistsError:
                        raise WorkbenchError("workfile_exists", "Choose a new Session workfile name.") from None
                finally:
                    os.unlink(staging, dir_fd=child)
            finally:
                os.close(child)
        relative = (area / "working" / filename).relative_to(self.workbench.workspace).as_posix()
        return {"status": "workfile-created", "workfile": relative, "sha256": digest(raw), "bytes": len(raw)}

    def propose(self, identifier, before, after, seconds):
        self.session._before_submit(seconds)
        self.verify_sources(())
        source, base = self._pinned_source(identifier)
        selectable = (self.workspace_proposals and self._in_scope(source["path"])
                      and PurePosixPath(source["path"]).suffix in EDITABLE)
        require((source["path"] in self.targets or selectable) and source["heading"] is None and "lines" not in source,
                "proposal_target_not_admitted", "Select the complete, admitted source of an allowed working copy.")
        maximum = None if self.workspace_access else MAX_DOCUMENT
        original = safe_text(base.decode(), maximum)
        safe_text(before, None if self.workspace_access else 4096)
        require((self.workspace_access or len(after.encode()) <= 4096) and original.count(before) == 1,
                "proposal_span_invalid", "Select one exact occurrence.")
        replacement = safe_text(original.replace(before, after, 1), maximum).encode()
        require(replacement != base, "proposal_unchanged", "Propose a meaningful change.")
        require(self.workspace_access or len(self.proposals) < 12, "proposal_limit",
                "The restricted Session has reached its working-copy limit.")
        parent = no_links(self._work_area() / "proposals")
        parent.mkdir(mode=0o700, exist_ok=True)
        proposal = "p-" + uuid4().hex
        path = parent / proposal
        path.mkdir(mode=0o700)
        name = "candidate" + PurePosixPath(source["path"]).suffix
        meta = {"proposal": proposal, "source": source["path"], "base_sha256": digest(base),
                "candidate_sha256": digest(replacement), "candidate": name,
                "session": self.session.id, "agent_handle": self.session.handle,
                "origin_environment": self.session.environment, "target_environment": self.primary,
                "scope": self.scope_path, "scope_sha256": self.scope_pin,
                "created_at": datetime.now(timezone.utc).isoformat(), "state": "proposed"}
        write_new(path / name, replacement)
        write_new(path / "record.json", (json.dumps(meta, indent=2) + "\n").encode())
        self.proposals[proposal] = (meta, identifier)
        return {"proposal": proposal, "id": identifier, "candidate_sha256": meta["candidate_sha256"],
                "status": "working-copy-created"}

    def verify_proposal(self, proposal):
        require(proposal in self.proposals, "proposal_not_owned", "Select a proposal from this Session.")
        meta, identifier = self.proposals[proposal]
        source, base = self._pinned_source(identifier)
        path = self._work_area() / "proposals" / proposal
        record, _ = json_record(path / "record.json")
        require(record == meta, "proposal_changed", "The proposal record changed.")
        candidate = read_regular(path / meta["candidate"], None if self.workspace_access else MAX_DOCUMENT)
        require(digest(candidate) == meta["candidate_sha256"], "proposal_changed", "The saved candidate changed.")
        maximum = None if self.workspace_access else MAX_DOCUMENT
        old = safe_text(base.decode(), maximum)
        revised = safe_text(candidate.decode(), maximum)
        extension = PurePosixPath(source["path"]).suffix
        syntax = {"state": "inapplicable", "reason": "No parser is required for this text proposal."}
        if extension in {".py", ".json"}:
            syntax = {"state": "passed", "method": "python compile" if extension == ".py" else "strict JSON parse"}
            try:
                if extension == ".py":
                    compile(revised, "<workbench proposal>", "exec", dont_inherit=True)
                else:
                    parse_json(revised)
            except RecursionError:
                syntax.update(state="unknown", reason="The parser exceeded its nesting capacity.")
            except (ValueError, SyntaxError, WorkbenchError) as error:
                syntax.update(state="failed", reason=type(error).__name__)
                if getattr(error, "lineno", None) is not None:
                    syntax["line"] = error.lineno
        diff = "".join(unified_diff(old.splitlines(keepends=True), revised.splitlines(keepends=True),
                                    fromfile="base", tofile="proposal"))
        preview = {"diff": diff}
        if len(diff.encode()) > MAX_DOCUMENT and "wb_exec_output" in self.enabled:
            output_id = workspace_execution.save_output(self.session, diff.encode())
            page = workspace_execution.read_output(self.session, output_id, 0)
            preview = {"diff": page.pop("output"), **page}
        elif len(diff.encode()) > MAX_DOCUMENT:
            preview = {"diff": None}
        return {"proposal": proposal, "id": identifier, "candidate_sha256": meta["candidate_sha256"],
                "base_sha256": meta["base_sha256"], "syntax": syntax,
                "verification": {"structural": "passed", "functional": "unperformed",
                                 "scientific": "unperformed"},
                "status": {"failed": "validation-failed", "unknown": "verification-incomplete"}.get(
                    syntax["state"], "ready-for-review"),
                **preview}

    def _proposal_handoff(self, action, task, proposal, note):
        verified = self.verify_proposal(proposal)
        require(verified["status"] == "ready-for-review", "proposal_verification_failed",
                "Correct the failed validation before submitting this proposal.")
        record, _ = self.proposals[proposal]
        folder = self._work_area() / "proposals" / proposal
        draft = no_links(folder / f"{action}-{digest(task.encode())[:24]}.json")
        payload = encoded({
            "kind": action, "task": task, "proposal": proposal, "note": safe_text(note, 2048),
            "note_author": self.session.handle,
            "source": record["source"], "base_sha256": verified["base_sha256"],
            "candidate": (folder / record["candidate"]).relative_to(self.workbench.workspace).as_posix(),
            "candidate_sha256": verified["candidate_sha256"],
            "origin_environment": self.session.environment, "integration_environment": self.primary,
            "syntax": verified["syntax"], "verification": verified["verification"],
        }) + b"\n"
        try:
            write_new(draft, payload)
        except FileExistsError:
            require(read_regular(draft, 8192) == payload, "draft_conflict",
                    "A different handoff draft already exists for this proposal and task.")
        require(read_regular(draft, 8192) == payload, "draft_unverified", "The local draft did not verify.")
        return {"ref": draft.relative_to(self.workbench.workspace).as_posix(), "sha256": digest(payload)}

    def _task(self, snapshot, task, *, read_only=False):
        require(CASE_ID.fullmatch(task), "invalid_case_task", "Select an exact coordination task ID.")
        row = snapshot["tasks"].get(task)
        if row is not None:
            offer = row["offer"]
            actors = (offer["actor"], offer["recipient"])
            owned = task in self.proposals or task in self.improvements
            same_scope = offer["scope_ref"] == self.scope_path
            improvement = task.startswith("improvement-") and "improvement" in self.case["actions"]
            local_offer = (actors == (self.session.environment, self.case["recipient"])
                           and offer["environment"] == self.primary
                           and (owned or (same_scope and (read_only or improvement))))
            delegated = (actors == (self.case["recipient"], self.session.environment)
                         and offer["environment"] == self.session.environment and task in self.case["return_tasks"])
            require(local_offer or delegated, "case_task_out_of_scope", "This task is outside the selected case grant.")
        else:
            require(task in self.proposals or task in self.improvements or task in self.case["return_tasks"],
                    "case_task_out_of_scope",
                    "This task is outside the selected case grant.")
        return row

    def _improvement_handoff(self, task, data):
        require(self.workspace_access or task in self.improvements or len(self.improvements) < 12,
                "improvement_limit", "The restricted Session has reached its improvement draft limit.")
        details = {key: safe_text(value, 1024) for key, value in data.items()}
        directory = no_links(self._work_area() / "improvements")
        directory.mkdir(mode=0o700, exist_ok=True)
        draft = no_links(directory / (task + ".json"))
        payload = encoded({
            "task": task, "origin_environment": self.session.environment, "session": self.session.id,
            "requester": self.session.handle, "agent_profile": self.session.agent_profile,
            "requested_integration_environment": self.primary,
            "scope_ref": self.scope_path, "scope_sha256": self.scope_pin,
            "verification": "requester-reported", **details,
        }) + b"\n"
        require(len(payload) <= 8192, "improvement_bound", "Use a shorter improvement handoff.")
        try:
            write_new(draft, payload)
        except FileExistsError:
            require(read_regular(draft, 8192) == payload, "draft_conflict",
                    "The original draft is retained. Send material follow-up through the same task.")
        require(read_regular(draft, 8192) == payload, "draft_unverified", "The improvement draft did not verify.")
        self.improvements[task] = None
        return {"ref": draft.relative_to(self.workbench.workspace).as_posix(), "sha256": digest(payload)}

    def _case_queue(self, seconds, after):
        require(not after or CASE_ID.fullmatch(after), "invalid_case_cursor", "Select the returned task ID.")
        snapshot = self.workbench.coordination_snapshot(self.case["case"], seconds=seconds)
        tasks = []
        for task in sorted(snapshot["tasks"]):
            if task <= after:
                continue
            row = snapshot["tasks"][task]
            try:
                self._task(snapshot, task, read_only=True)
            except WorkbenchError:
                continue
            tasks.append({"task": task, "state": row["state"],
                          "direction": "outgoing" if row["offer"]["actor"] == self.session.environment else "incoming"})
        result = {"revision": snapshot["revision"], "tasks": tasks[:32], "remaining": max(0, len(tasks) - 32)}
        if result["remaining"]:
            result["next_after"] = result["tasks"][-1]["task"]
        return result

    def _case_task_status(self, snapshot, task, row):
        result = {"status": row["state"] if row else "absent", "task": task, "revision": snapshot["revision"]}
        if row is None or "read_messages" not in self.case["actions"]:
            return result
        events = [item["event"] for item in snapshot["events"] if item["event"]["task"] == task]
        notes = []
        for event in events[-8:]:
            if "note" in event:
                try:
                    note = safe_text(event["note"], 1024)
                except WorkbenchError:
                    continue
                notes.append({"kind": event["kind"], "actor": event["actor"], "note": note})
        result["notes"] = notes
        if "return_record" in row:
            pin = row["return_record"]["result"]
            try:
                safe_text(pin["ref"], 1024)
            except WorkbenchError:
                result["result_status"] = "not-admitted"
            else:
                result["result"] = pin
        return result

    def _case_history(self, task, cursor, seconds):
        require(re.fullmatch(r"[0-9]+", cursor), "invalid_case_cursor", "Use zero or the returned cursor.")
        snapshot = self.workbench.coordination_snapshot(self.case["case"], seconds=seconds)
        self._task(snapshot, task, read_only=True)
        result = {"revision": snapshot["revision"], "notes": []}
        bytes_used = 0
        for index, item in enumerate(snapshot["events"]):
            event = item["event"]
            if index < int(cursor) or event["task"] != task or "note" not in event:
                continue
            try:
                note = safe_text(event["note"], None)
            except WorkbenchError:
                continue
            size = len(note.encode())
            if result["notes"] and bytes_used + size > MAX_DOCUMENT:
                result["next_cursor"] = str(index)
                break
            result["notes"].append({"at": item["at"], "actor": event["actor"], "kind": event["kind"], "note": note})
            bytes_used += size
        return result

    def _diagnostics(self):
        context = {
            "session_profile": self.session.profile,
            "agent_profile": self.session.agent_profile,
            "agent_profile_version": self.session.role_version,
            "recovery_state": self.session.recovery.get("record_state"),
            "governance_checked": True,
            "scope": self.scope_path,
            "scope_sha256": self.scope_pin,
            "startup_documents": [self.entries[identifier] for identifier in self.startup_ids
                                  if identifier in self.entries],
            "case_tasks": list(self.case["return_tasks"]) if self.case else [],
        }
        if self.workspace_access:
            accounting = self.session.conversation.context_status()
            last = accounting["last_attempt"] or {}
            return {"local_scope": "PASS", "operating_mode": "general-purpose-workspace",
                    "coordination": "case-selected" if self.case else "independent",
                    "environment_role": self.management_role, "profiles": context,
                    "available_tools": [spec["name"] for spec in self.specs],
                    "working_context": {"request_limit_bytes": accounting["active_request_limit_bytes"],
                                        "last_processed_bytes": last.get("serialized_request_bytes"),
                                        "compactions": accounting["compactions"]}}
        return {
            "local_scope": "PASS", "operational_checks": "NOT_TESTED",
            "evidence_scope": "selected local configuration and registered bindings",
            "case": "configured" if self.case else "case_grant_missing",
            "environment_role": self.management_role, "startup_source_count": len(self.startup_ids),
            "context": context,
            "bindings": self.capabilities("")["plugins"],
        }

    def _case_operation(self, action, data, seconds):
        deadline = monotonic() + seconds

        def remaining():
            seconds_left = deadline - monotonic()
            require(seconds_left > 0, "time_limit", "The coordination deadline elapsed.")
            return seconds_left

        wb = self.workbench
        if action == "improvement":
            require(re.fullmatch(r"[a-z][a-z0-9-]{0,79}", data["issue"]), "invalid_improvement_key",
                    "Choose one stable lowercase capability or issue identifier.")
            task = "improvement-" + digest(encoded((self.session.environment, self.scope_path, data["issue"])))[:24]
        elif action == "offer":
            task = data["proposal"]
            require(task in self.proposals, "proposal_not_owned", "Select a proposal from this Session.")
        else:
            task = data["task"]
            require(CASE_ID.fullmatch(task), "invalid_case_task", "Select an exact coordination task ID.")
            if action == "return":
                require(self.case and task in self.case["return_tasks"], "return_not_authorized",
                        "Select an assigned task from the configured return scope.")

        draft = None
        if action in {"offer", "return", "improvement"}:
            self.session._before_submit(remaining())
            self.verify_sources(())
            draft = (self._improvement_handoff(task, data) if action == "improvement"
                     else self._proposal_handoff(action, task, data["proposal"], data["note"]))
        if self.case is None or (action != "status" and action not in self.case["actions"]):
            return {"status": "draft-only" if draft else "unavailable", "draft": draft, "task": task,
                    "reason": "case_grant_missing" if self.case is None else "case_action_not_granted"}

        case = self.case["case"]
        try:
            snapshot = wb.coordination_snapshot(case, seconds=remaining())
            row = self._task(snapshot, task, read_only=action == "status")
            if action == "status":
                return self._case_task_status(snapshot, task, row)
            if action == "improvement" and row is not None:
                require(row["offer"]["actor"] == self.session.environment and row["offer"]["scope_ref"] == self.scope_path
                        and row["offer"]["recipient"] == self.case["recipient"]
                        and row["offer"]["environment"] == self.primary,
                        "case_task_out_of_scope", "The existing task belongs to a different origin or scope.")
                return {"status": "already-recorded", "task": task, "case_state": row["state"],
                        "revision": snapshot["revision"], "draft": draft}

            actor = self.session.environment
            event = {"kind": "offer" if action == "improvement" else action, "actor": actor, "task": task}
            if action in {"offer", "improvement"}:
                event.update(recipient=self.case["recipient"], environment=self.primary,
                             mode="independent", write_paths=[], scope_ref=self.scope_path, handoff=draft)
            elif action == "message":
                require(row, "unknown_case_task", "Select a recorded task in the current case.")
                event.update(topic="review", note=safe_text(data["note"], 2048))
            else:
                require(row and task in self.case["return_tasks"] and row["offer"]["recipient"] == actor,
                        "return_not_authorized", "The selected return task must be assigned to this Environment.")
                event.update(result=draft, note=safe_text(data["note"], 2048))

            if not self._event_recorded(snapshot, event):
                fingerprint = digest(encoded(event))
                if fingerprint in self.unconfirmed_events:
                    return {"status": "recording-unconfirmed", "reason": "case_readback_unconfirmed",
                            "task": task, "draft": draft}
                self.session._before_submit(remaining())
                self.verify_sources(())
                if draft:
                    if action != "improvement":
                        require(self.verify_proposal(data["proposal"])["status"] == "ready-for-review",
                                "proposal_verification_failed", "The candidate did not reverify before recording.")
                    require(digest(read_regular(wb.local(draft["ref"]), 8192)) == draft["sha256"],
                            "draft_unverified", "The local handoff changed before recording.")
                try:
                    remaining()
                    self.session.record("coordination_write_requested",
                                        {"task": task, "event_sha256": fingerprint, "revision": snapshot["revision"]})
                    remaining_seconds = remaining()
                    self.unconfirmed_events.add(fingerprint)
                    wb.coordination_record(case, snapshot["revision"], event, seconds=remaining_seconds)
                except ApiError as error:
                    if not error.acceptance_unknown:
                        self.unconfirmed_events.discard(fingerprint)
                        raise
                try:
                    snapshot = wb.coordination_snapshot(case, seconds=remaining())
                    confirmed = self._event_recorded(snapshot, event)
                except (WorkbenchError, OSError, KeyError, TypeError, ValueError):
                    confirmed = False
                if not confirmed:
                    return {"status": "recording-unconfirmed", "reason": "case_readback_unconfirmed",
                            "task": task, "draft": draft}
                self.unconfirmed_events.discard(fingerprint)
            row = self._task(snapshot, task)
            return {"status": "recorded-in-case", "task": task, "case_state": row["state"],
                    "revision": snapshot["revision"], "draft": draft, "receipt": "unconfirmed"}
        except (WorkbenchError, OSError) as error:
            if draft is None:
                raise
            return {"status": "draft-only", "task": task, "draft": draft,
                    "reason": diagnose(error, "record_coordination_event").code}

    @staticmethod
    def _event_recorded(snapshot, event):
        return any(item["event"] == event for item in snapshot["events"])

    def run(self, name, arguments, seconds=12, *, on_error=None):
        try:
            self.verify_sources(())
            if name not in OPERATIONS:
                return super().run(name, arguments, seconds, on_error=on_error)
            require(name in self.enabled, "tool_not_granted", "The selected scope does not grant this tool.")
            _, expected = OPERATIONS[name]
            require(self.workspace_access or len(arguments.encode()) <= 65536, "invalid_tool_arguments", "The arguments exceed the tool bound.")
            data = json.loads(arguments)
            if name == "wb_case_queue" and data == {}:
                data = {"after": ""}
            require(type(data) is dict and set(data) == set(expected)
                    and all(isinstance(value, str) for value in data.values()),
                    "invalid_tool_arguments", "Use the tool's bounded fields.")
            if name == "wb_exec":
                return workspace_execution.execute(self.session, self.provider_discovery, data["workdir"],
                                                   data["inputs"], data["command"], seconds)
            if name == "wb_exec_output":
                require(re.fullmatch(r"[0-9]{1,20}", data["offset"]), "invalid_output_locator", "Use the returned offset.")
                return workspace_execution.read_output(self.session, data["output_id"], int(data["offset"]))
            if name == "wb_campaign":
                require(self.active_campaign is not None, "campaign_inactive", "Start a sustained task explicitly.")
                return self.active_campaign.handle(self, **data)
            if name == "wb_task_checkpoint":
                workdirs = parse_json(data["workdirs"])
                require(type(workdirs) is list
                        and all(isinstance(value, str) and workspace_execution.WORK_ID.fullmatch(value)
                                and no_links(self.session.directory / "execution" / value / "inputs.json").is_file()
                                for value in workdirs), "invalid_working_copies", "Select existing working-copy names.")
                return self.session.save_task_checkpoint({**data, "workdirs": workdirs})
            if self.workspace_access:
                require(seconds > 0, "time_limit", "Continue the tool in the next time slice.")
            else:
                seconds = min(12, max(0.01, seconds))
            if name == "wb_discover":
                return self.provider_discovery.discover(data["directory"], data["mode"], data["query"], seconds)
            if name == "wb_open":
                return self.open_source(data["path"], data["heading"], data["lines"], seconds)
            if name == "wb_open_many":
                return self.open_many(data["requests"], seconds)
            if name == "wb_catalog_page":
                return self.catalog(data["query"], data["after"])
            if name == "wb_workfile":
                return self.create_workfile(data["filename"], data["content"], seconds)
            if name == "wb_admit":
                return self.admit_named(data["path"], data["heading"], seconds)
            if name == "wb_follow":
                return self.follow(data["id"], seconds)
            if name == "wb_inventory":
                return self.inventory(data["package"], seconds)
            if name == "wb_run_check":
                return self.run_check(data["check"], seconds)
            if name == "wb_propose":
                return self.propose(data["id"], data["before"], data["after"], seconds)
            if name == "wb_verify":
                return self.verify_proposal(data["proposal"])
            if name == "wb_capabilities":
                return self.capabilities(data["plugin"])
            if name == "wb_prepare_parking":
                return self.session.prepare_parking(data["summary"])
            if name == "wb_request_limit":
                require(re.fullmatch(r"[0-9]+", data["value"]), "invalid_limit",
                        "Supply a bounded integer as text.")
                return self.session.conversation.request_limit(data["field"], int(data["value"]), data["reason"])
            if name == "wb_diagnostics":
                return self._diagnostics()
            if name == "wb_case_queue":
                return self._case_queue(seconds, data["after"])
            if name == "wb_case_history":
                return self._case_history(data["task"], data["cursor"], seconds)
            action = {"wb_review": "offer", "wb_case_status": "status",
                      "wb_case_message": "message", "wb_case_return": "return",
                      "wb_improvement": "improvement"}[name]
            return self._case_operation(action, data, seconds)
        except (WorkbenchError, OSError, TypeError, ValueError, KeyError, SyntaxError) as error:
            diagnostic = diagnose(error, name)
            if on_error is not None:
                on_error(diagnostic.as_dict())
            return {"error": diagnostic.code}
