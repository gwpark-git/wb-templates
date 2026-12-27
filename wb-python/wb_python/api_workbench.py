"""Local workbench authority bindings for the independent Responses runtime."""
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from importlib.util import find_spec
import json
from math import isfinite
import os
from pathlib import Path, PurePosixPath
import re
import signal
import stat
import subprocess
import sys
from threading import Lock
from types import SimpleNamespace
from uuid import UUID, uuid4

from ._files import no_links, read_regular
from .api_diagnostics import ApiError, cause_of, diagnose, operation
from .api_runtime import Conversation, encoded, safe_text
from .errors import WorkbenchError, require
from .profiles import ProfileAccess


RUNTIME = "openai-responses"
MAX_DOCUMENT = 16384
JOURNAL_SCAN_BLOCK = 64 * 1024
DIGEST = re.compile(r"[a-f0-9]{64}")
PACKAGE = re.compile(r"wb-[a-z0-9-]{1,65}")
PRIVATE = {"external_references", "session_log", "user_requests", "workbench_state",
           "workbench_knowledge_internal_share", "workbench_exports"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stable_path(value):
    require(isinstance(value, str), "invalid_path", "Use a workspace-relative path string.")
    path = PurePosixPath(value)
    require(value == path.as_posix() and path.parts and not path.is_absolute()
            and ".." not in path.parts and not any(ord(char) < 32 for char in value),
            "invalid_path", "Select an exact workspace-relative path.")
    return path


def latest_task_commit(path):
    """Find the newest checkpoint event in a fixed, append-only journal prefix."""
    descriptor = os.open(no_links(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                "unsafe_path", "A regular single-link file is required.")
        offset = info.st_size
        terminated = False
        fragments = []
        while offset:
            count = min(offset, JOURNAL_SCAN_BLOCK)
            offset -= count
            stream.seek(offset)
            block = stream.read(count)
            require(len(block) == count, "journal_changed", "Inspect the original Session journal.")
            # The first real newline commits the line to its left, not the tail
            # to its right. A synthetic delimiter marks the start of the file.
            parts = ((b"\n" if offset == 0 else b"") + block).split(b"\n")
            while parts:
                fragment = parts.pop()
                if terminated:
                    fragments.append(fragment)
                if parts:
                    if terminated:
                        row = json.loads(b"".join(reversed(fragments)))
                        if row["kind"] == "task_checkpoint_saved":
                            return row
                    terminated = True
                    fragments = []
    raise WorkbenchError("checkpoint_unavailable", "The selected Session has no committed task checkpoint.")


class ApiWorkbench:
    """The selected local installation owns permissions and persistent state."""
    def __init__(self, workspace, config):
        self.workspace = no_links(workspace)
        owner = self.workspace / ".codex/session-protocols.json"
        with operation("load_workspace_config", str(owner), recovery="restart"):
            raw = read_regular(owner, 65536)
            cfg = json.loads(raw)
            require(isinstance(cfg, dict) and isinstance(cfg.get("excluded_paths", []), list),
                    "invalid_workspace_config", "Expected a Workspace configuration object with an exclusion list.")
            self.exclusions = {"external_references", *cfg.get("excluded_paths", [])}
            self.area = self.local(cfg["runtime_work_root"])
            require(self.area.is_dir(), "work_root_unavailable", "The configured runtime work root is missing.")
        self.config_pins = {owner: digest(raw)}
        with operation("validate_runtime_config", recovery="restart"):
            require(isinstance(config, dict) and isinstance(config.get("helpers"), dict)
                    and isinstance(config.get("plugin_dirs", []), (list, tuple)),
                    "invalid_runtime_config", "Expected a configuration object with a helper map and plugin directories.")
            self.agent_root = self.local(config["agent_root"])
            self.helpers = {}
            for name, spec in config["helpers"].items():
                require(isinstance(spec, dict) and isinstance(spec.get("sha256"), str)
                        and DIGEST.fullmatch(spec["sha256"]),
                        "invalid_helper_pin", "Each selected helper needs a path and a SHA-256 pin.")
                self.helpers[name] = {"path": str(stable_path(spec["path"])), "sha256": spec["sha256"]}
            require({"session", "activity", "agent"} <= self.helpers.keys(),
                    "missing_helper", "Configure the Session, activity and Agent Profile helpers.")
            self.plugin_dirs = tuple(str(stable_path(path)) for path in config.get("plugin_dirs", ()))
        session = self._checked_helper("session")
        require(self.local(self.helpers["activity"]["path"]) == session.with_name("profile_activity.py"),
                "wrong_helper_peer", "Pin the actual Session Protocols activity helper beside the entrypoint.")
        self.session_package = session.parents[1]
        self.profile_access = ProfileAccess(self.workspace, session, self.helpers["session"]["sha256"])

    @classmethod
    def from_file(cls, workspace, config):
        path = Path(config).absolute()
        with operation("load_runtime_config", str(path), recovery="restart",
                       action="Correct the selected configuration path or JSON and relaunch."):
            raw = read_regular(path, 65536)
            try:
                result = cls(workspace, json.loads(raw))
            except ApiError as error:
                if error.operation == "validate_runtime_config":
                    error.resource = str(path)
                raise
        result.config_pins[path] = digest(raw)
        return result

    def verify_configuration(self):
        for path, expected in self.config_pins.items():
            with operation("verify_runtime_config", str(path), recovery="repair",
                           action="Restore the exact approved configuration or start a new Session with the reviewed edition."):
                require(digest(read_regular(path, 65536)) == expected, "configuration_changed",
                        "The configuration changed after this Runtime loaded it.")

    def check_path(self, path, *, disclosure=False):
        chars = tuple(part.casefold() for part in path.parts)
        for item in self.exclusions:
            excluded = tuple(part.casefold() for part in stable_path(item).parts)
            require(chars[:len(excluded)] != excluded, "excluded_path", "The path is excluded by the Workspace.")
        if disclosure:
            require(not (set(chars) & PRIVATE) and not any(part.startswith(".") for part in chars),
                    "private_path", "Select a reviewed source outside private runtime and credential paths.")

    def local(self, value, *, disclosure=False):
        path = stable_path(value)
        self.check_path(path, disclosure=disclosure)
        return no_links(self.workspace / path)

    def _checked_helper(self, name):
        return self.check_helper_pin(self.helpers.get(name), name)

    def preflight_context(self, scope_path, agent_profile, *, sections=False):
        """Check the selected Org reader before chat creates a Session.

        This reads no document and grants no access. Activation still validates
        the complete Scope and each external read checks its helper again.
        """
        self.verify_configuration()
        if scope_path is not None:
            from .workbench_tools import json_record
            with operation("load_workbench_scope", scope_path, recovery="restart"):
                scope, _ = json_record(self.local(scope_path))
                require(isinstance(scope, dict), "scope_mismatch", "Select a Workbench scope object.")
                if "provider_read_roots" in scope:
                    return  # Workspace reads sections in process.
                startup = scope.get("startup")
                if startup is not None:
                    require(isinstance(startup, dict) and isinstance(startup.get("sources"), list),
                            "invalid_startup_scope", "Select an Agent Profile startup packet.")
                    if startup.get("agent_profile") == agent_profile:
                        sections = sections or any(isinstance(source, dict) and source.get("heading") is not None
                                                   for source in startup["sources"])
        if sections:
            self._checked_helper("context")

    def check_helper_pin(self, helper, name):
        resource = helper["path"] if helper else name
        with operation("verify_helper", resource, recovery="repair",
                       action="Restore the pinned helper or review its replacement before relaunching."):
            require(helper is not None, "missing_helper", "This operation needs a configured helper.")
            path = self.local(helper["path"])
            require(digest(read_regular(path, 262144)) == helper["sha256"],
                    "helper_changed", "The selected helper differs from its reviewed edition.")
            return path

    def call(self, helper, *arguments, seconds=12, action_name=None, stdin=None):
        self.verify_configuration()
        path = self._checked_helper(helper)
        if helper == "session":
            self._checked_helper("activity")
        return self.run_checked_helper(path, *arguments, seconds=seconds, action_name=action_name or helper,
                                       stdin=stdin)

    def run_checked_helper(self, path, *arguments, seconds=12, action_name, stdin=None, interpreter="python"):
        """Run an explicitly pinned helper with operator-constructed arguments."""
        self.verify_configuration()
        case_write = action_name == "record_coordination_event"
        writes = case_write or action_name in {"bind-runtime", "observe-runtime-job", "invoke", "note", "state"}
        instruction = ("Inspect the existing lifecycle record before retrying this write."
                       if writes else "Check the named helper and resource, then retry the operation.")
        require(interpreter in {"python", "sh"}, "invalid_helper_interpreter", "Select a supported checked interpreter.")
        command = ["/bin/sh"] if interpreter == "sh" else [sys.executable, "-E", "-s", "-B"]
        argv = [*command, str(path), *arguments]
        environment = {"PATH": os.defpath, "LANG": "C.UTF-8"}
        if Path(path) == self.workspace / self.helpers["session"]["path"]:
            # Preserve a partial or conflicting caller as-is. The pinned local
            # owner must never mistake an agent for an offline human operator.
            for key in ("CODEX_THREAD_ID", "CODEX_SESSION_ID"):
                if key in os.environ:
                    environment[key] = os.environ[key]
        try:
            with subprocess.Popen(argv, cwd=self.workspace, env=environment,
                                  stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as child:
                try:
                    stdout, stderr = child.communicate(input=stdin, timeout=seconds if isfinite(seconds) else None)
                except (KeyboardInterrupt, subprocess.TimeoutExpired):
                    # The helper and its ordinary descendants share this
                    # dedicated group. The terminal belongs to the operator.
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
                if child.returncode:
                    raise subprocess.CalledProcessError(child.returncode, argv, stdout, stderr)
        except subprocess.TimeoutExpired:
            raise ApiError("helper_timeout", "The workbench helper exceeded its deadline.",
                           operation=action_name, resource=str(path), cause="subprocess timeout",
                           action=instruction, acceptance_unknown=writes) from None
        except subprocess.CalledProcessError as error:
            detail = f"exit {error.returncode}"
            if case_write and error.returncode == 2 and b"Stale case revision" in (error.stderr or b""):
                raise ApiError("case_revision_changed", "The coordination case changed before recording.",
                               operation=action_name, resource=str(path), action=instruction) from None
            for snippet, reason in ((b"database is locked", "Agent Profile store is busy"),
                                    (b"one unique exact Org heading", "Org heading is missing or ambiguous"),
                                    (b"section exceeds output budget", "Org section exceeds the byte limit")):
                if snippet in (error.stderr or b""):
                    detail += f", {reason}"
                    break
            raise ApiError("helper_failed", "The workbench helper refused or failed the operation.",
                           operation=action_name, resource=str(path), cause=detail,
                           action=instruction, acceptance_unknown=writes and (not case_write or error.returncode != 2)) from None
        except OSError as error:
            raise diagnose(error, action_name, str(path), action=instruction) from None
        try:
            self.verify_configuration()
            require(case_write or action_name == "read_coordination_case" or len(stdout) <= 2_000_000,
                    "helper_output_bound", "The selected helper result is too large.")
            parsed = json.loads(stdout)
            require(isinstance(parsed, dict), "helper_output_invalid", "The helper did not return an object.")
            return parsed
        except ApiError as error:
            if writes:
                error.acceptance_unknown = True
                error.action = f"{error.action} {instruction}" if error.action else instruction
            raise
        except (WorkbenchError, ValueError) as error:
            raise ApiError(getattr(error, "code", "helper_output_invalid"), "The helper result could not be verified.",
                           operation=action_name, resource=str(path), cause=cause_of(error),
                           action=instruction, acceptance_unknown=writes) from None

    def session_helper(self, *args):
        return self.call("session", "--workspace", str(self.workspace), *args, action_name=args[0])

    def agent_helper(self, *args, seconds=12):
        exclusions = [item for rel in sorted(self.exclusions)
                      for item in ("--excluded-root", str(self.workspace / rel))]
        return self.call("agent", "--root", str(self.agent_root), *exclusions, *args,
                         seconds=seconds, action_name=args[0])

    def list_profiles(self):
        self.verify_configuration()
        with operation("list_session_profiles", str(self.workspace)):
            return self.profile_access.list()

    def list_agent_profiles(self):
        return [{"name": p["name"], "version": p["master_version"]}
                for p in self.agent_helper("status")["profiles"]]

    def plugins(self):
        found = []
        candidates = [(self.session_package, "workspace-installation")]
        for root in self.plugin_dirs:
            directory = self.local(root)
            candidates.extend((directory / name, "canonical-source")
                              for name in sorted(child.name for child in directory.iterdir())
                              if PACKAGE.fullmatch(name))
        for directory, kind in candidates[:96]:
            try:
                path = no_links(directory / "plugin.json")
                if not path.is_file():
                    path = directory / ".codex-plugin/plugin.json"
                manifest = json.loads(read_regular(path, 16384))
                name, version = manifest["name"], manifest["version"]
                if PACKAGE.fullmatch(name) and re.fullmatch(r"[0-9A-Za-z.+-]{1,32}", version):
                    skills = directory / "skills"
                    entries = []
                    if no_links(skills).is_dir():
                        entries = [p.name for p in sorted(skills.iterdir())
                                   if re.fullmatch(r"[a-z0-9-]{1,80}", p.name)
                                   and no_links(p / "SKILL.md").is_file()]
                    found.append({"name": name, "version": version, "edition": kind, "skills": entries})
            except (WorkbenchError, ValueError, KeyError, TypeError):
                continue
        return found

    def runtime_status(self, profile):
        return self.session_helper("runtime-status", "--profile", profile)

    def diagnose(self, profile, agent_profile, *, environment, scope, inspect_case=True, runtime_policy=None):
        """Inspect the selected configuration using its normal read-only helpers."""
        from . import __version__
        from .workbench_tools import WorkbenchTools

        with operation("diagnose_runtime", scope, action="Inspect the named scope, Profile or helper and retry."):
            self.verify_configuration()
            recovery = self.profile_access.recover_profile(profile, profile)
            require(recovery["state"] == "READY", "recovery_unavailable",
                    "Recovery for the selected Session Profile is unavailable.")
            profiles = self.list_agent_profiles()
            require(any(item["name"] == agent_profile for item in profiles), "unknown_agent_profile",
                    "Choose an existing Agent Profile.")
            for name in self.helpers:
                self._checked_helper(name)
            selection = SimpleNamespace(wb=self, profile=profile, environment=environment, runtime_policy=runtime_policy)
            tools = WorkbenchTools(selection, scope, (), agent_profile=agent_profile)
            if tools.packages:
                self.check_helper_pin(tools.inventory_helper, "Plugin Installer inventory")
            case = tools.case
            case_result = "NOT_APPLICABLE" if tools.workspace_access else "BLOCKED"
            if case is not None:
                case_result = "NOT_TESTED"
                if inspect_case:
                    self.coordination_snapshot(case["case"])
                    case_result = "PASS"
            observed = os.environ.get("SANDBOX_NAME")
            sdk = find_spec("openai") is not None
            policy = tools.limit_policy
            defaults = asdict(policy.defaults)
            if tools.workspace_access:
                for field in ("request_bytes", "retained_turns"):
                    if field not in policy.profile_defaults and field not in policy.ceilings:
                        defaults[field] = None
            result = {
                "runtime": {"name": "wb-agent-runtime", "implementation": "wb-python", "version": __version__},
                "environment": {"selected": environment, "observed": observed, "matches": observed == environment,
                                "role": tools.management_role, "integration_environment": tools.primary},
                "profiles": {"session": profile, "session_recovery": recovery["record_state"],
                             "agent": agent_profile, "admin": tools.user_id},
                "verified_helper_pins": sorted(self.helpers),
                "scope": tools.scope_status(),
                "limits": {"defaults": defaults, "ceilings": policy.ceilings,
                           "delegated_maximum": policy.delegated},
                "tool_bindings": tools.capabilities("")["plugins"],
                "plugin_inventory": self.plugins(),
                "checks": {"scope_and_profiles": "PASS", "runtime_configuration": "PASS",
                           "inventory_binding_pin": "PASS" if tools.packages else "NOT_APPLICABLE",
                           "sdk_discovery": "PASS" if sdk else "BLOCKED",
                           "workspace_execution": ("PASS" if "wb_exec" in tools.enabled else "BLOCKED")
                           if tools.execution_driver else "NOT_APPLICABLE",
                           "credential_route_configuration": "NOT_TESTED",
                           "selected_case_snapshot": case_result, "model_inference": "NOT_TESTED",
                           "operational_and_agentic_workflows": "NOT_TESTED"},
                "credential_interface": "OpenAI SDK with proxy placeholder fallback",
                "case_check_reason": "case_grant_missing" if case is None and not tools.workspace_access else None,
            }
            if runtime_policy is not None:
                result["runtime_policy"] = runtime_policy.inspect(runtime_policy.resolve(
                    model_contexts=tools.model_contexts, user_id=tools.user_id,
                    workspace_scope=tools.workspace_access, ceilings=policy.ceilings))
            return result

    def _coordination_call(self, case, *, seconds, request=None):
        action = "read_coordination_case" if request is None else "record_coordination_event"
        with operation(action, case):
            self.local(case)
            exclusions = [item for rel in sorted(self.exclusions) for item in ("--exclude", rel)]
            return self.call("coordination", "--workspace", str(self.workspace), "--case", case,
                             *exclusions, "snapshot" if request is None else "record",
                             action_name=action, seconds=seconds,
                             stdin=None if request is None else encoded(request))

    def coordination_snapshot(self, case, *, seconds=12):
        return self._coordination_call(case, seconds=seconds)

    def coordination_record(self, case, revision, event, *, seconds=12):
        return self._coordination_call(case, seconds=seconds,
                                       request={"expected": revision, "event": event})

    def open_session(self, profile, confirmation, *, environment, record_text=False):
        self.verify_configuration()
        with operation("recover_session_profile", profile, recovery="restart"):
            recovery = self.profile_access.recover_profile(profile, confirmation)
            require(recovery["state"] == "READY", "recovery_unavailable",
                    "Repair the selected Profile's recovery before starting.")
        require(isinstance(environment, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", environment),
                "invalid_environment", "Identify the actual agent environment.")
        identity = str(uuid4())
        directory = self.area / identity
        with operation("create_session_directory", str(directory), recovery="restart"):
            directory.mkdir(mode=0o700)
        self.session_helper("bind-runtime", "--session", identity, "--runtime", RUNTIME,
                            "--profile", profile, "--confirmation", confirmation,
                            "--work-dir", directory.relative_to(self.workspace).as_posix())
        return ApiSession(self, profile, recovery, environment, identity, directory, record_text)

    def _recovery_directory(self, profile, session_id):
        with operation("select_recovery_session", "Session UUID"):
            require(str(UUID(session_id)) == session_id, "invalid_session", "Select an exact independent Session UUID.")
        sessions = self.runtime_status(profile)["sessions"]
        require(any(s["session_id"] == session_id and s["runtime"] == RUNTIME for s in sessions),
                "unknown_session", "This independent Session is outside the selected Profile.")
        return self.area / session_id

    def recover_task_checkpoint(self, profile, session_id):
        directory = self._recovery_directory(profile, session_id)
        with operation("recover_task_checkpoint", session_id):
            row = latest_task_commit(directory / "events.jsonl")
            identifier = row["checkpoint"]
            require(str(UUID(identifier)) == identifier, "invalid_checkpoint", "Use the original task checkpoint ID.")
            path = directory / "task-checkpoints" / f"{identifier}.json"
            contents = read_regular(path, None)
            require(digest(contents) == row["sha256"], "checkpoint_changed", "Inspect the original checkpoint and journal.")
            value = json.loads(contents)
            require(value["session"] == session_id and value["checkpoint"] == identifier,
                    "invalid_checkpoint", "The checkpoint does not belong to this Session.")
            return value

    def recover_handoff(self, profile, session_id):
        directory = self._recovery_directory(profile, session_id)
        handoff = directory / "HANDOFF.org"
        with operation("read_handoff", str(handoff)):
            raw = read_regular(handoff, 16384)
        # Read the final bounded event without replaying the whole conversation.
        event_path = directory / "events.jsonl"
        with operation("verify_handoff_event", str(event_path)):
            no_links(event_path)
            with os.fdopen(os.open(event_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as journal:
                observed = os.fstat(journal.fileno())
                require(stat.S_ISREG(observed.st_mode) and observed.st_nlink == 1,
                        "handoff_unverified", "An ordinary single-link journal is required.")
                size = journal.seek(0, os.SEEK_END)
                journal.seek(max(size - 4096, 0))
                tail = journal.read(4096)
            require(tail.endswith(b"\n"), "handoff_unverified", "No complete final handoff event was recorded.")
            event = json.loads(tail.splitlines()[-1])
            require(isinstance(event, dict) and event.get("kind") == "session_saved"
                    and event.get("handoff_sha256") == digest(raw),
                    "handoff_unverified", "The handoff and saved lifecycle event do not agree.")
        return raw.decode()


class ReadTools:
    """Only exact operator-selected entries can cross the API boundary."""
    def __init__(self, workbench, documents, *, share_plugins=False):
        self.workbench = workbench
        self.entries = {}
        self.selectors = {}
        self.next_id = 1
        self.plugins = workbench.plugins() if share_plugins else []
        limit = getattr(self, "entry_limit", 24)
        require(limit is None or len(documents) <= limit, "document_limit", "Choose within the restricted scope's document bound.")
        for path, heading in documents:
            with operation("admit_document", path, recovery="restart",
                           action="Check the selected document path, heading and byte limit before relaunching."):
                self.admit(path, heading)

    def admit(self, path, heading, *, suffixes=(".org", ".md", ".txt"), expected=None,
              seconds=12, reuse=False, lines=None, verified_page=None):
        self.workbench.verify_configuration()
        target = self.workbench.local(path, disclosure=True)
        suffix = target.suffix.casefold()
        require(suffix in suffixes and
                (heading is None or (isinstance(heading, str) and suffix == ".org")),
                "document_type", "Select a supported source and, for Org, an optional exact heading.")
        pin = verified_page["sha256"] if verified_page is not None else self.source_digest(path, seconds)
        require(expected is None or pin == expected, "source_changed", "The admitted source has changed.")
        key = (path, heading, tuple(lines or ()))
        if reuse:
            source = self.entries.get(self.selectors.get(key))
            if source is not None:
                require(source["sha256"] == pin, "source_changed", "The admitted source has changed.")
                return source
        limit = getattr(self, "entry_limit", 24)
        require(limit is None or len(self.entries) < limit, "document_limit",
                "This restricted Session's document bound was reached; use /drop for unneeded sources.")
        identifier = f"d{self.next_id}"
        self.next_id += 1
        source = {"id": identifier, "path": path, "heading": heading, "sha256": pin}
        if lines is not None:
            source["lines"] = lines
        self.entries[identifier] = source
        try:
            if verified_page is None:
                self.read(identifier, seconds)
        except BaseException:
            del self.entries[identifier]
            raise
        self.selectors.setdefault(key, identifier)
        return source

    def revoke(self, identifier):
        require(identifier in self.entries, "not_admitted", "Select an admitted document ID.")
        source = self.entries.pop(identifier)
        key = (source["path"], source["heading"], tuple(source.get("lines", ())))
        if self.selectors.get(key) == identifier:
            self.selectors.pop(key)

    def _pinned_source(self, identifier):
        require(identifier in self.entries, "not_admitted", "Select an admitted document ID.")
        source = self.entries[identifier]
        with operation("verify_document", f"{identifier} {source['path']}", recovery="repair",
                       action=f"Restore the pinned edition or use /drop {identifier} to remove its dependent context."):
            raw = self.source_bytes(source["path"])
            require(digest(raw) == source["sha256"], "source_changed", "The admitted source has changed.")
        return source, raw

    def source_bytes(self, path):
        return read_regular(self.workbench.local(path, disclosure=True), 262144)

    def source_digest(self, path, seconds=12):
        return digest(self.source_bytes(path))

    def verify_sources(self, identifiers):
        self.workbench.verify_configuration()
        for identifier in sorted(identifiers):
            require(identifier in self.entries, "not_admitted", "Select an admitted document ID.")
            source = self.entries[identifier]
            with operation("verify_document", f"{identifier} {source['path']}", recovery="repair",
                           action=f"Restore the pinned edition or use /drop {identifier} to remove its dependent context."):
                require(self.source_digest(source["path"]) == source["sha256"], "source_changed", "The admitted source has changed.")

    def read(self, identifier, seconds=12):
        self.workbench.verify_configuration()
        source, raw = self._pinned_source(identifier)
        return self.document_text(source, raw, seconds)

    def document_text(self, source, raw, seconds):
        identifier = source.get("id", "local")
        with operation("read_document", f"{identifier} {source['path']}"):
            if source["heading"] is None:
                body = raw.decode("utf-8")
                if "lines" in source:
                    safe_text(body, 262144)
                    first, last = source["lines"]
                    pieces = body.splitlines(keepends=True)
                    require(first <= len(pieces), "line_range", "The starting line is outside the document.")
                    body = "".join(pieces[first - 1:last])
            else:
                body = self.heading_text(source, raw, seconds)
            return {**source, "text": safe_text(body, MAX_DOCUMENT)}

    def heading_text(self, source, raw, seconds):
        try:
            result = self.workbench.call("context", "--workspace", str(self.workbench.workspace),
                                         "section", "--path", source["path"], "--heading=" + source["heading"],
                                         "--max-bytes", str(MAX_DOCUMENT), seconds=seconds,
                                         action_name="read_org_section")
        except ApiError as error:
            if error.operation == "read_org_section":
                error.resource = f"{source.get('id', 'local')} {source['path']} :: {source['heading']}"
            raise
        require(result["source_sha256"] == source["sha256"], "source_changed", "The admitted source has changed.")
        return result["text"]

    def run(self, name, arguments, seconds=12, *, on_error=None):
        try:
            require(len(arguments) <= 1024, "invalid_tool_arguments", "Tool arguments exceed their bound.")
            args = json.loads(arguments)
            if name == "wb_read" and type(args) is dict and set(args) == {"id"} and type(args["id"]) is str:
                return self.read(args["id"], seconds=seconds if getattr(self, "workspace_access", False)
                                 else min(12, max(0.01, seconds)))
            if name == "wb_catalog" and type(args) is dict and set(args) == {"query"} and type(args["query"]) is str:
                return self.catalog(args["query"])
        except WorkbenchError as error:
            if on_error is not None:
                on_error(diagnose(error, name).as_dict())
            return {"error": error.code}
        except (OSError, TypeError, ValueError, KeyError) as error:
            if on_error is not None:
                on_error(diagnose(error, name).as_dict())
        return {"error": "invalid_tool_request"}

    def catalog(self, query, after=""):
        require(not after or re.fullmatch(r"d[1-9][0-9]{0,11}", after), "invalid_document_cursor", "Use the returned document cursor.")
        start = int(after[1:]) if after else 0
        needle = query.casefold()
        found = []
        result = {"documents": found, "plugins": [v for v in self.plugins if needle in str(v).casefold()][:48] if not after else []}
        for identifier, entry in self.entries.items():
            if int(identifier[1:]) <= start or needle not in str(entry).casefold():
                continue
            if len(found) == 24:
                result["next_after"] = found[-1]["id"]
                break
            found.append(entry)
        return result


class ApiSession:
    """Records belong to the registered independent work directory."""
    def __init__(self, wb, profile, recovery, environment, identity, directory, record_text):
        self.wb, self.profile, self.recovery = wb, profile, recovery
        self.environment, self.id, self.directory = environment, identity, directory
        self.record_text = record_text
        self.instance = self.conversation = None
        self.role_version = None
        self.state = "BOUND"
        self.handle = f"{RUNTIME}:{identity}"
        self._lock = Lock()
        self.log = directory / "events.jsonl"
        self.last_event_at = None
        self.last_error = None
        self.last_tool_error = None
        self.agent_observation = None
        self.observation = "UNKNOWN"
        self._pending_event = None
        self._partial_event = False
        self._finish_request = None
        self._previous_memory = None
        self._saved_event_pending = False
        self._parking_summary = None
        self.latest_task_checkpoint = None
        self.runtime_policy = self.runtime_settings = self.campaign = None
        info = no_links(directory).stat()
        self._directory_identity = (info.st_dev, info.st_ino)
        with operation("create_session_journal", str(self.log), recovery="restart"):
            fd = os.open(self.log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as stream:
                info = os.fstat(stream.fileno())
                self._journal_identity = (info.st_dev, info.st_ino)
        self.record("session_bound", {"profile": profile, "environment": environment, "session": identity})

    def record(self, kind, details):
        self._flush_event()
        payload = dict(details)
        if kind.startswith("model_") and self.instance:
            payload.setdefault("agent_profile", self.agent_profile)
            payload.setdefault("agent_instance", self.instance["id"])
        if kind == "tool_error":
            self.last_tool_error = payload
        if "text" in payload and not self.record_text:
            raw = payload.pop("text").encode()
            payload.update(sha256=digest(raw), utf8_bytes=len(raw))
        entry = {"at": datetime.now(timezone.utc).isoformat(), "kind": kind, **payload}
        self._pending_event = (entry["at"], encoded(entry) + b"\n")
        self._flush_event()

    def _flush_event(self):
        if self._pending_event is None:
            return
        with operation("append_session_event", str(self.log), recovery="repair",
                       action="Repair access to the original journal. Use /status to inspect pending records."):
            if self._partial_event:
                raise self._journal_partial_error()
            no_links(self.log)
            recorded_at, payload = self._pending_event
            fd = os.open(self.log, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                info = os.fstat(fd)
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                        and (info.st_dev, info.st_ino) == self._journal_identity,
                        "journal_identity_changed", "The original Session journal is unavailable.")
                if os.write(fd, payload) != len(payload):
                    self._partial_event = True
                    raise self._journal_partial_error()
                self._pending_event = None
                self.last_event_at = recorded_at
            finally:
                os.close(fd)

    def _journal_partial_error(self):
        return ApiError("journal_partial", "The journal has a partial event and needs reconciliation.",
                        operation="append_session_event", resource=str(self.log), recovery="reconcile",
                        action="Capture usage and Session state with /status, then reconcile the original journal before opening another Session.")

    def activate_agent(self, profile, *, client, model, budget, documents=(), limits=None,
                       reasoning=None, share_role=False, share_plugins=False, initial=(), workbench_scope=None,
                       runtime_policy=None):
        require(self._lock.acquire(blocking=False), "runtime_busy", "Wait for the current operation.")
        try:
            return self._activate(profile, client, model, budget, documents, limits, reasoning,
                                  share_role, share_plugins, tuple(initial), workbench_scope, runtime_policy)
        finally:
            self._lock.release()

    def _activate(self, profile, client, model, budget, documents, limits, reasoning,
                  share_role, share_plugins, initial, workbench_scope, runtime_policy):
        require(self.state == "BOUND", "invalid_state", "Activate one Agent Profile in a fresh Session.")
        self.runtime_policy = runtime_policy
        if workbench_scope is None:
            tools = ReadTools(self.wb, tuple(documents), share_plugins=share_plugins)
        else:
            from .workbench_tools import WorkbenchTools
            with operation("load_workbench_scope", workbench_scope, recovery="restart",
                           action="Verify the consumer authority and selected scope before relaunching."):
                tools = WorkbenchTools(self, workbench_scope, tuple(documents), agent_profile=profile,
                                       share_plugins=share_plugins)
            self.record("workbench_scope", tools.scope_status())
        if runtime_policy is not None:
            self.runtime_settings = runtime_policy.resolve(model_contexts=getattr(tools, "model_contexts", {}),
                                                           user_id=getattr(tools, "user_id", None),
                                                           workspace_scope=getattr(tools, "workspace_access", False),
                                                           ceilings=getattr(tools, "limit_policy", None).ceilings
                                                           if workbench_scope is not None else None)
            require(not limits and model == runtime_policy.model, "runtime_policy_conflict",
                    "The runtime policy selects the model and initial operational settings.")
            limits = self.runtime_settings["limits"]
            reasoning = self.runtime_settings["reasoning"]
            self.record("runtime_policy_activated", {"path": runtime_policy.source, "sha256": runtime_policy.pin,
                                                     "effective": self.runtime_settings})
        require(len(initial) <= 2, "too_many_startup_sources", "Select at most two additional admitted startup source IDs.")
        startup_ids = tuple(dict.fromkeys((*getattr(tools, "startup_ids", ()), *initial)))
        initial_sources = [tools.read(identifier) for identifier in startup_ids]
        # Validate model settings before allocating persistent Agent Profile state.
        conversation = Conversation(client, model, budget, tools, self.record, limits=limits,
                                    reasoning=reasoning, initial_sources=initial_sources,
                                    before_submit=self._before_submit, limit_policy=getattr(tools, "limit_policy", None))
        self.agent_profile = profile
        task = "Read-only interactive OpenAI API Runtime"
        if workbench_scope is not None:
            task = "wb-agent-runtime Workspace Session" if tools.workspace_access else "Scoped wb-agent-runtime Session"
        self.instance = self.wb.agent_helper("invoke", "--name", profile, "--caller", self.id,
                                            "--task", task,
                                            "--runtime-agent", self.handle)
        self._note_instance_state(self.instance)
        snapshot_path = Path(self.instance["instance_path"]) / "snapshot.json"
        with operation("load_agent_snapshot", str(snapshot_path), recovery="restart"):
            snapshot = json.loads(read_regular(snapshot_path, 262144))
            require(snapshot.get("name") == profile, "role_mismatch", "The allocated Agent Profile snapshot disagrees.")
        self.role_version = snapshot["version"]
        self.role = snapshot
        self.state = "ACTIVE"
        if share_role:
            role = snapshot["persona"]
            role_text = encoded({k: role[k] for k in ("purpose", "limits") if k in role}).decode()
            conversation = Conversation(client, model, budget, tools, self.record, limits=limits,
                                        reasoning=reasoning, role=role_text, initial_sources=initial_sources,
                                        before_submit=self._before_submit, limit_policy=getattr(tools, "limit_policy", None))
        self.conversation = conversation
        if runtime_policy is not None:
            conversation.configure_runtime_policy(self.runtime_settings, runtime_policy)
        self.record("agent_activated", {"profile": profile, "version": self.role_version,
                                        "instance": self.instance["id"], "runtime_agent": self.handle,
                                        "model": model, "reasoning": reasoning, "role_shared": share_role,
                                        "documents": list(tools.entries.values()), "startup_sources": startup_ids,
                                        "plugin_index_shared": share_plugins})
        self.record("execution_limit_settings", conversation.limit_status())
        self.role_shared = share_role
        self.plugin_index_shared = share_plugins
        return self

    def observe(self):
        try:
            result = self.wb.session_helper("observe-runtime-job", "--session", self.id, "--runtime-agent", self.handle)
        except WorkbenchError as error:
            self.record("observation_unavailable", diagnose(error, "observe_process", self.id).as_dict())
            raise
        self.observation = result["state"]
        self.record("process_registered", {"state": self.observation, "runtime_agent": self.handle})
        return result

    def status(self):
        info = {"environment": self.environment, "runtime": RUNTIME, "session": self.id,
                "session_profile": self.profile, "state": self.state, "activity": "busy" if self._lock.locked() else "idle",
                "recovery": self.recovery, "events": str(self.log), "approvals": [],
                "approval_scope": "Operator-selected tool grants and existing Workbench authority.",
                "observation_registration": self.observation, "last_event_at": self.last_event_at,
                "pending_event": self._pending_event is not None, "last_error": self.last_error,
                "task_checkpoint": self.latest_task_checkpoint,
                "last_tool_error": self.last_tool_error, "agent_instance_readback": self.agent_observation}
        if self.instance is not None:
            info.update(agent_profile=self.agent_profile, instance=self.instance["id"], role_version=self.role_version)
        if self.conversation is not None:
            agent = self.conversation
            limits = agent.effective_limits()
            limit_status = agent.limit_status()
            info.update(model=agent.model, reasoning=agent.reasoning, usage=dict(agent.usage),
                        budget=agent.budget.snapshot(), retained_turns=len(agent.turns),
                        limits={name: setting["active"] for name, setting in limit_status["fields"].items()},
                        limit_settings=limit_status, checkpoint=agent.checkpoint(),
                        context=agent.context_status(),
                        tools=["wb_catalog", "wb_read"] if limits.tool_calls else [],
                        documents=list(agent.tools.entries.values())[-24:], document_reference_count=len(agent.tools.entries),
                        startup_sources=list(agent.initial_sources),
                        role_shared=self.role_shared, plugin_index_shared=self.plugin_index_shared)
            if hasattr(agent.tools, "scope_status"):
                info["workbench_scope"] = agent.tools.scope_status()
                if limits.tool_calls:
                    info["tools"] = [tool["name"] for tool in agent.tools.specs]
            if limit_status["pending_request"] is not None:
                info["approvals"].append({"operation": "runtime_limit", **limit_status["pending_request"]})
        if self._parking_summary is not None:
            info["approvals"].append({"operation": "park", "summary": self._parking_summary})
        if self.runtime_policy is not None:
            info["runtime_policy"] = {"path": self.runtime_policy.source, "sha256": self.runtime_policy.pin,
                                      "mode": self.runtime_policy.mode}
        if self.campaign is not None:
            info["campaign"] = self.campaign.summary()
        return info

    def turn(self, message, on_event=None, *, allowed_tools=None, campaign=False):
        return self._run_operation(
            lambda: self.conversation.turn(message, on_event, allowed_tools=allowed_tools, campaign=campaign)
        )

    def resume(self, on_event=None):
        return self._run_operation(lambda: self.conversation.resume(on_event))

    def cancel_pending(self):
        return self._run_operation(self.conversation.cancel_pending)

    def configure_budget(self, selection):
        return self._run_operation(lambda: self.conversation.configure_budget(selection))

    def set_limits(self, **changes):
        return self._run_operation(lambda: self.conversation.set_limits(**changes))

    def reset_limits(self):
        return self._run_operation(lambda: self.conversation.reset_limits())

    def decide_limit_request(self, *, approve):
        require(type(approve) is bool, "invalid_limit_decision", "Select explicit approval or refusal.")
        return self._run_operation(lambda: self.conversation.decide_limit_request(approve))

    def _run_operation(self, action):
        require(self._lock.acquire(blocking=False), "runtime_busy", "Wait for the current turn.")
        try:
            with operation("check_active_instance", self.id,
                           action="Inspect /status and /participants. Complete pending Parking before sending more requests."):
                require(self.state == "ACTIVE" and self.conversation is not None,
                        "invalid_state", "Activate the selected Agent Profile or finish the pending handoff.")
                self._flush_event()
            with operation("run_turn", self.id):
                return action()
        except WorkbenchError as error:
            self.last_error = diagnose(error, "run_turn", self.id).as_dict()
            raise
        finally:
            self._lock.release()

    def park(self, summary):
        return self._finish("PARKED", summary)

    def save_task_checkpoint(self, state):
        require(self.state == "ACTIVE" and state["status"] in {"active", "blocked", "verified"},
                "invalid_task_status", "Select active, blocked, or verified for the active Session.")
        for key in ("objective", "progress", "next_action"):
            safe_text(state[key], None)
        info = no_links(self.directory).stat()
        require((info.st_dev, info.st_ino) == self._directory_identity, "session_directory_changed",
                "The original Session directory changed.")
        parent = no_links(self.directory / "task-checkpoints")
        parent.mkdir(mode=0o700, exist_ok=True)
        identifier = str(uuid4())
        path = parent / f"{identifier}.json"
        raw = encoded({**state, "session": self.id, "checkpoint": identifier})
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as target:
            target.write(raw)
            target.flush()
            os.fsync(target.fileno())
        receipt = {"checkpoint": identifier, "sha256": digest(raw), "status": state["status"]}
        self.record("task_checkpoint_saved", receipt)
        self.latest_task_checkpoint = receipt
        return receipt

    def prepare_parking(self, summary):
        """Stage model-written text while the turn holds the Session lock."""
        require(self.state == "ACTIVE" and self._parking_summary is None, "parking_already_pending",
                "The operator can confirm or dismiss the current Parking draft.")
        safe_text(summary, 4096)
        require(all(c in "\n\t" or c.isprintable() for c in summary), "invalid_parking_summary",
                "Use printable text and line breaks for the Parking draft.")
        self._parking_summary = summary
        return {"status": "parking-confirmation-required"}

    def parking_draft(self):
        return self._parking_summary

    def confirm_parking(self):
        return self._finish("PARKED", None)

    def dismiss_parking(self):
        self._run_operation(self._dismiss_parking)

    def _dismiss_parking(self):
        self.record("parking_draft_dismissed", {})
        self._parking_summary = None

    def close(self, summary):
        return self._finish("DONE", summary)

    def drop_source(self, identifier):
        require(self._lock.acquire(blocking=False), "runtime_busy", "Wait for the current operation.")
        try:
            require(self.state == "ACTIVE" and self.conversation is not None, "invalid_state",
                    "An active conversation is required.")
            self._flush_event()
            return self.conversation.drop_source(identifier)
        finally:
            self._lock.release()

    def _instance_ref(self):
        return ("--name", self.agent_profile, "--id", str(self.instance["id"]), "--caller", self.id)

    def _note_instance_state(self, row):
        self.agent_observation = {"state": row["state"], "checked_at": datetime.now(timezone.utc).isoformat()}

    def _instance_status(self, seconds=12):
        row = self.wb.agent_helper("instance-status", *self._instance_ref(), seconds=seconds)
        require(row["caller"] == self.id and row["runtime_agent"] == self.handle
                and row["id"] == self.instance["id"] and row["generation"] == self.instance["generation"],
                "instance_identity_conflict",
                "The Agent Instance identity changed.")
        self._note_instance_state(row)
        return row

    def _before_submit(self, remaining):
        with operation("check_session_binding", self.id, recovery="repair",
                       action="Inspect the exact Session binding before retrying."):
            current = self.wb.profile_access.runtime_binding(self.id)
            require(isinstance(current, dict) and current.get("profile") == self.profile
                    and current.get("runtime") == RUNTIME
                    and current.get("work_dir") == self.directory.relative_to(self.wb.workspace).as_posix(),
                    "session_binding_conflict", "The independent Session binding changed or disappeared.")
        with operation("check_active_instance", self.id, recovery="repair",
                       action="Inspect the exact Agent Instance lifecycle before retrying."):
            require(remaining > 0, "time_limit", "The turn deadline elapsed before checking the Agent Instance.")
            seconds = remaining if self.runtime_policy is not None else min(12, remaining)
            require(self._instance_status(seconds=seconds)["state"] == "ACTIVE", "instance_state_conflict",
                    "The recorded Agent Instance is no longer ACTIVE.")

    def _finish_instance(self, state, handoff, contents):
        row = self._instance_status()
        require(row["state"] in {"ACTIVE", state}, "instance_state_conflict",
                "The Agent Instance has a conflicting lifecycle state.")
        evidence = handoff.relative_to(self.wb.workspace).as_posix()
        current_memory = row["memory_sha256"]
        if self._previous_memory is None and row["state"] == "ACTIVE":
            self._previous_memory = current_memory
        if current_memory == self._previous_memory:
            self.wb.agent_helper("note", *self._instance_ref(), "--body-file", str(handoff), "--evidence", evidence)
            row = self._instance_status()
        # Verify both a newly written note and an earlier note with a lost acknowledgement.
        memory_path = Path(self.instance["instance_path"]) / "memory.json"
        with operation("verify_handoff_note", str(memory_path), recovery="reconcile",
                       action="Inspect the prepared handoff and recorded note before changing the Agent Instance state."):
            memory = json.loads(read_regular(memory_path, 262144))
            pin = digest(json.dumps(memory, ensure_ascii=False, sort_keys=True,
                                    allow_nan=False, separators=(",", ":")).encode())
            require(pin == row["memory_sha256"] and any(
                item["body"] == contents and item["evidence"] == [evidence]
                and item["generation"] == row["generation"] for item in memory
            ), "handoff_memory_unconfirmed",
                "The Agent Instance memory does not contain the exact prepared handoff.")
            require(read_regular(handoff, 16384) == contents.encode(), "handoff_unverified",
                    "The prepared handoff changed while saving its note.")
            require(row["state"] in {"ACTIVE", state}, "instance_state_conflict",
                    "The Agent Instance has a conflicting lifecycle state.")
        if row["state"] != state:
            self.wb.agent_helper("state", *self._instance_ref(), "--state", state)
        require(self._instance_status()["state"] == state, "lifecycle_unconfirmed",
                "Inspect the recorded Agent Instance lifecycle state.")

    def _finish(self, state, summary):
        require(self._lock.acquire(blocking=False), "runtime_busy", "Interrupt or finish the current turn first.")
        try:
            handoff = self.directory / "HANDOFF.org"
            with operation("save_handoff", str(handoff), recovery="repair",
                           action="Reconcile the named record and retry the same /park or /quit command."):
                require(self.state in {"BOUND", "ACTIVE", "SAVING"}, "invalid_state",
                        "This independent Session has already closed.")
                self._flush_event()
                if self._finish_request is None:
                    heading = "Operator summary"
                    if summary is None and state == "PARKED":
                        summary = self._parking_summary
                        require(summary is not None, "parking_draft_missing", "There is no Parking draft to confirm.")
                        heading = "Model-drafted summary confirmed by the operator"
                    safe_text(summary, 8192)
                    contents = (f"#+title: Independent API Session {self.id}\n\n"
                                f"Session Profile = {self.profile}\nEnvironment = {self.environment}\n"
                                f"Requested lifecycle = {state}\n"
                                f"Agent Profile instance = {self.instance['id'] if self.instance else 'none'}\n"
                                f"Usage = {self.conversation.usage if self.conversation else {}}\n\n"
                                f"* {heading}\n" + summary + "\n")
                    if self.conversation is not None and self.conversation.checkpoint() is not None:
                        contents += ("\n* Pending execution at save\n"
                                     f"{self.conversation.checkpoint()}\n"
                                     "Use the local event journal to reconcile completed operations.\n")
                    if self.latest_task_checkpoint is not None:
                        contents += ("\n* Latest saved task checkpoint\n"
                                     f"{self.latest_task_checkpoint['checkpoint']}\n"
                                     "Use recover-task for the saved objective, verified progress and work copies.\n")
                    if self.conversation is not None:
                        proposals = getattr(self.conversation.tools, "proposals", {})
                        if proposals:
                            contents += ("\n* Working-copy proposals\n"
                                         + "\n".join(f"- {proposal}" for proposal in proposals) + "\n"
                                         "Inspect the same Session's events.jsonl for review drafts and case receipts.\n")
                        improvements = getattr(self.conversation.tools, "improvements", {})
                        if improvements:
                            contents += ("\n* Improvement requests\n"
                                         + "\n".join(f"- {task}" for task in improvements) + "\n"
                                         "Inspect the same Session's events.jsonl and the selected case for recorded outcomes.\n")
                    self._finish_request = (state, contents)
                target_state, contents = self._finish_request
                require(state == target_state, "finish_already_pending",
                        "Use the original /park or /quit command to complete the prepared handoff.")
                self.state = "SAVING"
                directory_info = no_links(self.directory).stat()
                require((directory_info.st_dev, directory_info.st_ino) == self._directory_identity,
                        "session_directory_changed", "The assigned Session directory changed.")
                try:
                    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                    with os.fdopen(os.open(handoff, flags, 0o600), "wb") as target:
                        target.write(contents.encode())
                        target.flush()
                        os.fsync(target.fileno())
                except FileExistsError:
                    pass
                require(read_regular(handoff, 16384) == contents.encode(), "handoff_unverified",
                        "The independent Session handoff did not verify.")
                if self.instance is not None:
                    self._finish_instance(state, handoff, contents)
                require(read_regular(handoff, 16384) == contents.encode(), "handoff_unverified",
                        "The prepared handoff changed before the saved event.")
                if not self._saved_event_pending:
                    self._saved_event_pending = True
                    self.record("session_saved", {"state": state, "handoff_sha256": digest(contents.encode())})
                self.state = state
                self._parking_summary = None
                return handoff
        except WorkbenchError as error:
            self.last_error = diagnose(error, "save_handoff", str(self.directory)).as_dict()
            raise
        finally:
            self._lock.release()
