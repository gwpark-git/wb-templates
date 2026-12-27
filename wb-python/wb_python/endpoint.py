"""One-request restricted stdio endpoint; no listener, SSH or agent manager.

Trusted deployment selects the policy/principal. Wire payloads cannot choose
them. A receipt handle references native acknowledgement evidence, not a second
request state authority. Actual SSH identity/account enforcement is external.
"""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass, field, replace
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from . import capacity
from .artifacts import ArtifactAccess, ArtifactRegistration
from .contracts import (RequestReference, build_request, canonical_cwd, fields,
                        native_id, opaque_id, profile_name)
from .errors import WorkbenchError, require
from ._files import no_links, read_regular
from .profiles import ProfileAccess
from .receipts import ReceiptLog
from .workbench import Workbench
from .wire import (MAX_WIRE_REQUEST, OPERATIONS, REMOTE_SCHEMA, correlation_id,
                   decode_request, encode_response, response)

POLICY_SCHEMA = "wb.python.endpoint-policy.v1"


@dataclass(frozen=True)
class OperatorPolicy:
    """Trusted local admission subset; never an underlying wb approval grant."""
    principal: str
    operations: frozenset
    profiles: frozenset
    threads: tuple
    workspace: str
    helper_path: str
    helper_sha256: str
    native_socket: str
    caller_thread: str
    receipt_root: str
    artifact_root: str | None = None
    artifacts: tuple = ()
    capacity: dict | None = None
    source_path: str | None = field(default=None, compare=False, repr=False)

    @classmethod
    def from_dict(cls, value):
        extended = type(value) is dict and value.get("schema") == "wb.python.endpoint-policy.v2"
        optional = ("artifacts", "capacity") if extended else ("artifacts",)
        fields(value, ("schema", "principal", "operations", "profiles", "threads", "workspace",
                       "profile_helper", "native_socket", "caller_thread", "receipt_root"), optional)
        require(extended or value["schema"] == POLICY_SCHEMA, "invalid_policy", "Unsupported operator policy version.")
        principal = opaque_id(value["principal"])
        operations, profiles, threads = value["operations"], value["profiles"], value["threads"]
        require(type(operations) is list and len(operations) <= len(OPERATIONS)
                and all(type(op) is str and op in OPERATIONS for op in operations)
                and len(set(operations)) == len(operations), "invalid_policy", "Policy operations must be a unique closed subset.")
        require(type(profiles) is list and len(profiles) <= 32
                and all(type(p) is str for p in profiles) and len(set(profiles)) == len(profiles),
                "invalid_policy", "Policy Profile names must be an explicit bounded unique list.")
        for profile in profiles:
            profile_name(profile)
        require(type(threads) is dict and len(threads) <= 32,
                "invalid_policy", "Policy Threads must be an explicit bounded mapping.")
        for identity, profile in threads.items():
            native_id(identity)
            require(profile in profiles, "invalid_policy", "Every policy Thread must belong to a selected Profile.")
        fields(value["profile_helper"], ("path", "sha256"))
        helper = value["profile_helper"]
        require(type(helper["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", helper["sha256"]),
                "invalid_policy", "The installed Profile helper needs an exact SHA256 pin.")
        for path in (value["workspace"], helper["path"], value["native_socket"], value["receipt_root"]):
            canonical_cwd(path)
        native_id(value["caller_thread"])
        artifact_root, artifacts = None, ()
        if "artifacts" in value:
            fields(value["artifacts"], ("root", "registrations"))
            artifact_root = canonical_cwd(value["artifacts"]["root"])
            entries = value["artifacts"]["registrations"]
            require(type(entries) is list and len(entries) <= 64,
                    "invalid_policy", "Artifact registrations must be bounded operator data.")
            checked = []
            for entry in entries:
                fields(entry, ("id", "thread_id", "turn_id", "native_item_id", "relative_path", "media_type", "bytes", "sha256"))
                registration = ArtifactRegistration(**entry)
                require(registration.thread_id in threads, "invalid_policy", "Artifact Thread lies outside the policy subset.")
                checked.append(registration)
            require(len({entry.id for entry in checked}) == len(checked), "invalid_policy", "Artifact IDs must be unique.")
            artifacts = tuple(checked)
        return cls(principal, frozenset(operations), frozenset(profiles), tuple(sorted(threads.items())),
                   value["workspace"], helper["path"], helper["sha256"], value["native_socket"],
                   value["caller_thread"], value["receipt_root"], artifact_root, artifacts,
                   capacity.policy_settings(value.get("capacity", {"role": "Ordinary"})) if extended else None)

    @classmethod
    def load(cls, path):
        path = no_links(path)
        try:
            info = path.stat()
            require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                    "unsafe_policy", "Deployment policy must be private and owned by the endpoint account.")
            raw = read_regular(path, MAX_WIRE_REQUEST)
            return replace(cls.from_dict(json.loads(raw)), source_path=str(path))
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            raise WorkbenchError("invalid_policy", "The trusted deployment policy is unavailable or invalid.") from None

    def admit(self, operation):
        require(operation in self.operations, "operation_not_authorized", "Deployment policy does not admit this operation.")

    def profile(self, profile):
        profile_name(profile)
        require(profile in self.profiles, "profile_not_authorized", "Profile is outside the deployment subset.")

    def thread(self, profile, thread_id):
        self.profile(profile)
        native_id(thread_id)
        require(dict(self.threads).get(thread_id) == profile, "thread_not_authorized",
                "Native Thread is outside the selected deployment Profile scope.")


def _native_reference(reference):
    return {"profile": reference.session.profile, "thread_id": reference.session.thread_id,
            "session_id": reference.session.session_id, "queued_submission_id": reference.queue_id,
            "client_user_message_id": reference.client_message_id, "turn_id": reference.turn_id,
            "correlation_item_id": reference.correlation_item_id}


class Endpoint:
    def __init__(self, policy, *, _profiles=None, _workbench=None, _local_branch_research=False):
        require(type(policy) is OperatorPolicy, "invalid_policy", "Use a validated trusted operator policy.")
        self.policy = policy
        self._profiles, self._workbench = _profiles, _workbench
        self._local_branch_research = _local_branch_research
        self._receipts = None
        self._mutation_attempted = self._write_returned = False
        self._known_reference = None
        self._known_handle = None

    def _profile_access(self):
        if self._profiles is None:
            self._profiles = ProfileAccess(self.policy.workspace, self.policy.helper_path, self.policy.helper_sha256)
        return self._profiles

    def _receipt_log(self):
        if self._receipts is None:
            root = ReceiptLog(self.policy.receipt_root).directory
            namespace = no_links(root / ("principal-" + hashlib.sha256(self.policy.principal.encode()).hexdigest()))
            namespace.mkdir(mode=0o700, exist_ok=True)
            self._receipts = ReceiptLog(namespace)
        return self._receipts

    def _wb(self):
        if self._workbench is None:
            enabled = {"read"}
            for wire, native in (("session.resume", "resume"), ("request.submit", "submit"), ("request.start", "start")):
                if wire in self.policy.operations:
                    enabled.add(native)
            artifacts = ArtifactAccess(self.policy.artifact_root, self.policy.artifacts) if self.policy.artifact_root else None
            self._workbench = Workbench(self._profile_access(), self.policy.native_socket,
                                        allowed_threads=dict(self.policy.threads), caller_thread=self.policy.caller_thread,
                                        enabled_operations=enabled, receipt_log=self._receipt_log(), artifacts=artifacts,
                                        _branch_guard=self._branch_guard if self._local_branch_research else None)
        if self.policy.capacity is not None:
            self._workbench.native_page_bytes = capacity.MAX_MESSAGE
        return self._workbench

    def _branch_guard(self, reference):
        self._profile_access().verify_branch_route(reference, self.policy.principal, self.policy.native_socket)

    def _legacy_guard(self, profile, thread):
        from contextlib import nullcontext
        profiles = self._profiles or (self._workbench.profiles if self._workbench is not None else self._profile_access())
        guard = getattr(profiles, 'legacy_guard', None)
        return guard(profile, thread) if guard is not None else nullcontext()

    def _visible_profiles(self):
        profiles = self._profile_access()
        return profiles.list_for(self.policy.principal, self.policy.threads)

    def _owned_reference(self, handle, *, _under_guard=False):
        require(type(handle) is str and re.fullmatch(r"[0-9a-f]{64}", handle),
                "invalid_identifier", "Use the published application request_handle, not a native queue/Turn ID.")
        try:
            ref = self._receipt_log().read(handle)
        except WorkbenchError:
            raise WorkbenchError("request_not_authorized", "Request handle is unavailable in this deployment principal's receipt namespace.") from None
        self.policy.thread(ref.session.profile, ref.session.thread_id)
        if _under_guard:
            return self._checked_receipt(ref)
        with self._legacy_guard(ref.session.profile, ref.session.thread_id):
            return self._checked_receipt(ref)

    def _checked_receipt(self, ref):
        require(ref.session.cwd == self.policy.workspace, "request_not_authorized", "Request handle belongs to a different workspace.")
        return ref

    @staticmethod
    def _snapshot(handle, value):
        ref = RequestReference.from_dict(value["reference"])
        return {"request_handle": handle, "native": _native_reference(ref),
                "state": value["state"], "source": value["source"],
                "thread_status": value["thread_status"], "active_flags": value["active_flags"],
                "progress": None, "event_replay_supported": False}

    def _dispatch(self, operation, args, *, scoped=False):
        self.policy.admit(operation)
        selection = ("session_id", "main_activation") if scoped else ()
        if operation == "profile.list":
            fields(args, ())
            known = self._visible_profiles()
            return {"profiles": [{"profile": p} for p in sorted(self.policy.profiles & set(known))]}
        if operation == "profile.inspect":
            fields(args, ("profile",), ("thread_id",))
            self.policy.profile(args["profile"])
            if "thread_id" in args:
                self.policy.thread(args["profile"], args["thread_id"])
            require(args["profile"] in self._visible_profiles(), "profile_unavailable", "Selected Profile is not registered.")
            result = {"profile": args["profile"], "registered": True}
            if "thread_id" in args:
                recovery = self._profile_access().recovery(args["profile"], args["thread_id"])
                result.update(thread_id=args["thread_id"], recovery_state=recovery["state"],
                              record_state=recovery.get("record_state"), handoff_sha256=recovery.get("handoff_sha256"))
            return result
        if operation == "session.list":
            fields(args, ())
            return {"sessions": [self._session(profile, thread, False, scoped) for thread, profile in self.policy.threads]}
        if operation in ("session.attach", "session.resume"):
            resume = operation == "session.resume"
            fields(args, ("profile", "thread_id") + (selection if resume else ()))
            return self._session(args["profile"], args["thread_id"], resume, scoped,
                                 args.get("main_activation"), native_id(args["session_id"]) if scoped and resume else None)
        if operation == "request.submit":
            fields(args, ("profile", "thread_id", "request", *selection), ("resume",))
            expected = {"expected_session": native_id(args["session_id"])} if scoped else {}
            self.policy.thread(args["profile"], args["thread_id"])
            resume = args.get("resume", False)
            require(type(resume) is bool, "invalid_contract", "Resume must be an explicitly selected boolean.")
            if resume:
                self.policy.admit("session.resume")
            selected = build_request(args["request"])
            wb = self._wb()
            if self.policy.capacity is not None and resume:
                # The older envelope still obeys the admitted account's narrower settings.
                session = wb.attach(args["profile"], args["thread_id"], expected_activation=args.get("main_activation"), **expected)
                capacity.admit_legacy(self, session, selected)
            if resume:
                self._mutation_attempted, self._write_returned = True, False
            session = wb.attach(args["profile"], args["thread_id"], resume=resume,
                                expected_activation=args.get("main_activation"), **expected)
            if self.policy.capacity is not None:
                capacity.admit_legacy(self, session, selected)
            self._mutation_attempted, self._write_returned = True, False
            ref = wb.submit(session, selected.as_dict())
            self._known_reference, self._write_returned = ref, True
            # Workbench.submit already durably records this exact reference in
            # the configured principal namespace. Do not duplicate that write.
            answer = self._ack(ref)
            self._known_handle = answer["request_handle"]
            return answer
        if operation in ("request.status", "request.events", "request.result", "request.start", "request.artifact"):
            fields(args, ("request_handle", "artifact_id") if operation == "request.artifact" else ("request_handle",))
            handle = args["request_handle"]
            ref = self._owned_reference(handle)  # Gate before creating/reading a native connection.
            self._known_reference, self._known_handle = ref, handle
            if operation == "request.artifact":
                artifact_id = opaque_id(args["artifact_id"])
                registration = next((a for a in self.policy.artifacts if a.id == artifact_id), None)
                require(registration is not None and registration.thread_id == ref.session.thread_id,
                        "artifact_not_authorized", "Artifact is outside the selected request registration scope.")
                raw = self._wb().artifact(ref, artifact_id)
                return {"request_handle": handle, "artifact": registration.descriptor(),
                        "encoding": "base64", "data": base64.b64encode(raw).decode("ascii")}
            wb = self._wb()
            if operation == "request.start":
                self._mutation_attempted, self._write_returned = True, False
                self._known_reference = ref
                updated = wb.start(ref)
                self._known_reference, self._write_returned = updated, True
                return {"request_handle": handle, "native": _native_reference(updated)}
            if operation == "request.events":
                events = []
                for event in wb.events(ref):
                    events.append({"kind": "snapshot", **self._snapshot(handle, event)} if event["kind"] == "snapshot" else event)
                return {"request_handle": handle, "events": events, "event_replay_supported": False}
            value = wb.status(ref) if operation == "request.status" else wb.result(ref)
            result = self._snapshot(handle, value)
            if operation == "request.result":
                result.update(messages=value["messages"], code_execution=value["code_execution"],
                              artifacts=value["artifacts"], error=value["error"])
            return result
        raise WorkbenchError("unsupported_operation", "Unsupported closed endpoint operation.")

    @staticmethod
    def _ack(ref):
        return {"request_handle": ReceiptLog.reference_id(ref), "acceptance": "native_acknowledged",
                "native": _native_reference(ref), "request_sha256": ref.request_sha256}

    def _session(self, profile, thread_id, resume, scoped=False, activation=None, expected_session=None):
        self.policy.thread(profile, thread_id)
        if resume:
            self.policy.admit("session.resume")
            self._mutation_attempted, self._write_returned = True, False
        expected = {"expected_session": expected_session} if scoped and resume else {}
        ref = (self._wb().attach(profile, thread_id, resume=True, expected_activation=activation, **expected)
               if resume else self._wb().attach(profile, thread_id))
        if resume:
            self._write_returned = True
        return {"profile": ref.profile, "thread_id": ref.thread_id, "session_id": ref.session_id,
                "native_resume_requested": resume, **({"main_activation": ref.main_activation} if scoped else {})}

    @staticmethod
    def _public_error(error):
        result = {"code": error.code, "message": error.message, "acceptance_unknown": error.acceptance_unknown}
        reference = getattr(error, "reference", None)
        if type(reference) is dict:
            # Preserve known lost-ack IDs without forwarding private paths/config.
            selected = {}
            for key in ("thread_id", "client_message_id", "request_sha256", "queue_id", "turn_id"):
                value = reference.get(key)
                if value is None:
                    continue
                try:
                    if key == "request_sha256":
                        require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "invalid_identifier", "Invalid hash.")
                    elif key == "queue_id":
                        opaque_id(value)
                    else:
                        native_id(value)
                except WorkbenchError:
                    continue
                selected[key] = value
            if type(reference.get("session")) is dict:
                try:
                    selected["thread_id"] = native_id(reference["session"].get("thread_id"))
                except WorkbenchError:
                    pass
            if selected:
                result["known_native_reference"] = selected
                if "queue_id" in selected:
                    result["native_acknowledged"] = True
        return result

    def _preserve_effect(self, error):
        if self._known_reference is not None and not hasattr(error, "reference"):
            error.reference = self._known_reference.as_dict()
        result = self._public_error(error)
        if self._known_handle is not None:
            result["request_handle"] = self._known_handle
        return result

    def handle(self, raw):
        identity = None
        schema = REMOTE_SCHEMA
        self._mutation_attempted = self._write_returned = False
        self._known_reference = None
        self._known_handle = None
        try:
            request = decode_request(raw, extensions={capacity.PROTOCOL: capacity.OPERATIONS})
            identity = request["id"]
            schema = request["schema"]
            dispatch = self._dispatch if schema == REMOTE_SCHEMA else lambda op, args: capacity.dispatch(self, op, args)
            value = response(identity, result=dispatch(request["operation"], request["arguments"]), schema=schema)
            encode_response(value)
            return value
        except WorkbenchError as error:
            return response(identity or getattr(error, "wire_id", None), error=self._preserve_effect(error), schema=schema)
        except (OSError, KeyError, TypeError, ValueError, RecursionError):
            error = WorkbenchError("endpoint_failure", "Restricted endpoint lookup or output failed; inspect retained acknowledgement evidence and do not replay automatically.",
                                   acceptance_unknown=self._mutation_attempted and not self._write_returned)
            return response(identity, error=self._preserve_effect(error), schema=schema)

    def close(self):
        if self._workbench is not None:
            self._workbench.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="One-request restricted wb-python stdio endpoint")
    parser.add_argument("--policy", required=True, help="Trusted deployment-selected private policy; never supplied by wire payload")
    args = parser.parse_args(argv)
    endpoint = None
    try:
        policy = OperatorPolicy.load(args.policy)
        endpoint = Endpoint(policy)
        raw = sys.stdin.buffer.read(MAX_WIRE_REQUEST + 1)
        value = endpoint.handle(raw)
    except WorkbenchError as error:
        value = response(None, error=Endpoint._public_error(error))
    finally:
        if endpoint is not None:
            endpoint.close()
    sys.stdout.buffer.write(encode_response(value) + b"\n")
    return 3 if "error" in value else 0


if __name__ == "__main__":
    raise SystemExit(main())
