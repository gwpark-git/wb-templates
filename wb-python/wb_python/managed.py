"""Local operator and Notebook interface to managed Session Protocols investigations."""

from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading
import types
import time
import uuid

from ._files import no_links, read_regular
from ._managed_native import ManagedNative
from . import _global_guest, _study_context
from .capacity import ExpandedRequest
from .contracts import (
    build_request,
    canonical_cwd,
    encoded,
    fields,
    native_id,
    opaque_id,
    profile_name,
    text,
)
from .errors import WorkbenchError, require
from .profiles import ProfileAccess, pinned_module
from .workbench import TERMINAL

# Published Global siblings accepted by routes with a standalone Affiliated owner
# pin. Other editions require an explicit operator pin.
_GLOBAL_OWNER_PINS = {
    "4fb799f20ac9109bb370057a0bc75c55ed8d4017a10257b57ecff1a00a8783f5",
    "97bcd219fbc87aff1414b3009aace7cb495409e2605bb8f1c211b07078c27673",
}
_AFFILIATION_IMPORT = threading.Lock()


def _affiliation_module(pin):
    # The sibling import resolves only to the same already-verified bytes, even
    # if an installed file changes between its hash check and module loading.
    package_name = "_wb_managed_package_" + uuid.uuid4().hex
    package = types.ModuleType(package_name)
    package.__path__ = []
    sibling = package_name + ".agent_profiles"
    with _AFFILIATION_IMPORT:
        path = Path(pin["path"]).with_name("agent_profiles.py")
        edition = pin.get("global_sha256")
        if edition is None:
            edition = hashlib.sha256(read_regular(path, 262144)).hexdigest()
            require(
                edition in _GLOBAL_OWNER_PINS,
                "helper_changed",
                "Unrecognized Global owner edition.",
            )
        peer = pinned_module(path, edition, sibling)
        sys.modules[package_name] = package
        sys.modules[sibling] = peer
        try:
            owner = pinned_module(
                pin["path"], pin["sha256"], package_name + ".affiliations"
            )
            require(
                callable(
                    getattr(
                        getattr(owner, "AffiliationStore", None), "settlement", None
                    )
                ),
                "affiliation_owner_unsupported",
                "This managed partner route requires Agent Profiles 0.4.2 with proof-bound settlement.",
            )
            return owner
        finally:
            del sys.modules[sibling]
            del sys.modules[package_name]


def _now():
    return datetime.now(timezone.utc).isoformat()


def _read_route(path):
    path = no_links(path)
    info = path.stat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.geteuid()
        and not info.st_mode & 0o077,
        "unsafe_policy",
        "Use a private operator-owned managed policy.",
    )
    route = json.loads(read_regular(path, 65536))
    fields(
        route,
        (
            "schema",
            "principal",
            "profiles",
            "workspace",
            "profile_helper",
            "endpoint",
            "caller",
            "native_socket",
            "native_executable",
            "native_sha256",
            "runtime_home",
            "native_work_root",
            "worker_uid",
            "config_sha256",
            "provider",
            "model",
            "retirement_scope",
        ),
        ("affiliations", "global_guests", "origin", "main_targets", "profile_context", "study_settings",
         "refresh_profile_context", "notebook_rules", "authenticated_rule_rows"),
    )
    require(
        route["schema"] == "wb.python.managed-local.v1",
        "invalid_policy",
        "Unsupported managed local policy.",
    )
    for key in (
        "workspace",
        "native_socket",
        "native_executable",
        "runtime_home",
        "native_work_root",
    ):
        canonical_cwd(route[key])
    require(
        route.get("origin", "operator") in ("operator", "notebook", "main"),
        "invalid_policy",
        "Unknown local interface.",
    )
    for key in ("principal", "endpoint", "provider", "model"):
        opaque_id(route[key])
    if "authenticated_rule_rows" in route:
        require(type(route["authenticated_rule_rows"]) is bool
                and (not route["authenticated_rule_rows"] or route.get("origin") == "notebook"),
                "invalid_policy", "Saved rule projection requires an authenticated Notebook route.")
    if "study_settings" in route:
        study_settings = route["study_settings"]
        fields(study_settings, ("models",), ("default_effort",))
        models = study_settings["models"]
        require(type(models) is dict and 0 < len(models) <= 16 and route["model"] in models,
                "invalid_policy", "Admit a bounded list including the configured default model.")
        for model, efforts in models.items():
            opaque_id(model)
            require(type(efforts) is list and len(efforts) <= 12,
                    "invalid_policy", "Admit a bounded reasoning-effort list for each model.")
            require(len({opaque_id(effort) for effort in efforts}) == len(efforts),
                    "invalid_policy", "Duplicate reasoning effort in study policy.")
        require("default_effort" not in study_settings or
                study_settings["default_effort"] in models[route["model"]],
                "invalid_policy", "The default reasoning effort must be admitted for the default model.")
    native_id(route["caller"])
    require(
        type(route["worker_uid"]) is int
        and route["worker_uid"] > 0
        and route["worker_uid"] != os.geteuid()
        and type(route["profiles"]) is list
        and len(route["profiles"]) <= 32
        and all(profile_name(p) for p in route["profiles"])
        and len(set(route["profiles"])) == len(route["profiles"]),
        "invalid_policy",
        "Invalid private worker identity or local Profile scope.",
    )
    for key in ("config_sha256", "native_sha256"):
        require(
            isinstance(route[key], str) and re.fullmatch("[a-f0-9]{64}", route[key]),
            "invalid_policy",
            "Expected an exact edition.",
        )
    root = no_links(route["native_work_root"])
    info = root.stat()
    require(
        root.is_dir()
        and info.st_uid == os.geteuid()
        and not info.st_mode & 0o022
        and not root.is_relative_to(route["workspace"])
        and not Path(route["workspace"]).is_relative_to(root),
        "unsafe_policy",
        "Native work areas require a separate broker-owned allocation directory.",
    )
    resources = route["retirement_scope"]
    if resources != "native-only":
        fields(resources, ("helper", "policy"))
        fields(resources["helper"], ("path", "sha256"))
        canonical_cwd(resources["policy"])
    _study_context.validate_context(route.get("profile_context", {}), route["profiles"])
    refresh = route.get("refresh_profile_context", [])
    require(type(refresh) is list and all(profile_name(name) in route.get("profile_context", {}) for name in refresh)
            and len(set(refresh)) == len(refresh), "invalid_policy",
            "Only named, pinned Profile context routes can refresh source editions.")
    for name, target in route.get("main_targets", {}).items():
        require(
            name in route["profiles"],
            "invalid_policy",
            "Main target outside the local scope.",
        )
        fields(target, ("thread", "session", "cwd"))
        native_id(target["thread"])
        native_id(target["session"])
        canonical_cwd(target["cwd"])
    fields(route["profile_helper"], ("path", "sha256"))
    if "affiliations" in route:
        affiliation = route["affiliations"]
        fields(affiliation, ("path", "sha256", "policy"), ("global_sha256", "identity_mode"))
        require(affiliation.get("identity_mode", "path-and-name") in ("path-and-name", "session-owner"),
                "invalid_policy", "Unknown affiliation identity mode.")
        canonical_cwd(affiliation["policy"])
    if "global_guests" in route:
        _global_guest.validate(route["global_guests"], route["profiles"])
    return route


class ManagedStudies:
    """Use a private local policy selected by the authenticated application."""

    @classmethod
    def from_policy(cls, path, *, expected_principal=None):
        route = _read_route(path)
        require(
            expected_principal is None or expected_principal == route["principal"],
            "principal_mismatch",
            "Local principal differs.",
        )
        pin = route["profile_helper"]
        return cls(
            path, route, ProfileAccess(route["workspace"], pin["path"], pin["sha256"])
        )

    def __init__(self, path, route, profiles):
        self._path, self._route, self._profiles = path, route, profiles
        self._native = None
        self.principal = route["principal"]
        self.uses_saved_rule_rows = route.get("authenticated_rule_rows", False)

    def close(self):
        if self._native is not None:
            self._native.close()
            self._native = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _check_policy(self, profile=None):
        require(
            _read_route(self._path) == self._route,
            "managed_route_changed",
            "Reload the changed local deployment policy.",
        )
        if profile is not None:
            require(
                profile_name(profile) in self._route["profiles"],
                "profile_not_authorized",
                "Profile outside local operator scope.",
            )

    def _owner(self, name, profile, *args):
        self._check_policy(profile)
        func = getattr(self._profiles._helper, "managed_" + name, None)
        require(
            callable(func),
            "managed_unavailable",
            "Selected Session Protocols edition lacks this managed operation.",
        )
        try:
            return func(
                self._profiles.workspace,
                self._profiles._config,
                profile,
                self.principal,
                *args
            )
        except WorkbenchError:
            raise
        except (ValueError, KeyError, TypeError, OSError):
            raise WorkbenchError(
                "managed_unavailable",
                "The current owner refused this operation or could not verify its evidence.",
            ) from None

    def _dispatch(self, profile, operation, callback, requesting_scope=None, *, parent_input=False):
        try:
            if parent_input:
                return self._owner("parent_effect", profile, operation, callback)
            if requesting_scope is not None:
                return self._owner("notebook_effect", profile, operation, callback, requesting_scope)
            return self._owner("effect", profile, operation, callback)
        except (OSError, ValueError, TypeError, KeyError):
            previous = self._action(profile, "lookup", operation=operation)
            if previous.get("state") == "EXECUTING":
                return previous
            raise

    def _action(self, profile, name, **req):
        return self._owner("action", profile, name, req)

    def _worker(self):
        if self._native is None:
            self._native = ManagedNative(self._route)
        return self._native

    def _location(self, b):
        rel = Path(b["work_dir"])
        require(
            not rel.is_absolute()
            and ".." not in rel.parts
            and re.fullmatch("managed-[0-9a-f]{64}", rel.name),
            "managed_scope_invalid",
            "Unknown owner allocation layout.",
        )
        owner_dir = no_links(self._profiles.workspace / rel / ".broker")
        return owner_dir, no_links(Path(self._route["native_work_root"]) / rel.name)

    def _scope(self, activation, thread, session):
        require(
            type(activation) is int and activation > 0,
            "invalid_contract",
            "Select a current activation.",
        )
        return dict(
            activation=activation,
            thread=native_id(thread),
            session=native_id(session),
            endpoint=self._route["endpoint"],
        )

    def _designate_main(self, profile, kind, request):
        self._check_policy(profile)
        target = self._route.get("main_targets", {}).get(profile)
        require(
            target is not None,
            "managed_unavailable",
            "No trusted native Main candidate is configured.",
        )
        self._worker().verify(target["thread"], target["session"], target["cwd"])
        req = dict(
            request,
            thread=target["thread"],
            session=target["session"],
            endpoint=self._route["endpoint"],
        )
        result = self._action(profile, kind, **req)
        return self._receipt(result)

    def enroll(
        self,
        profile,
        operation,
        confirmation,
        expected_binding_sha256,
        expected_handoff_sha256,
    ):
        return self._designate_main(
            profile,
            "enroll",
            dict(
                operation=native_id(operation),
                confirmation=text(confirmation, 8192),
                expected_binding_sha256=expected_binding_sha256,
                expected_handoff_sha256=expected_handoff_sha256,
            ),
        )

    def recover_main(
        self, profile, activation, operation, confirmation, expected_handoff_sha256
    ):
        return self._designate_main(
            profile,
            "recover-main",
            dict(
                operation=native_id(operation),
                activation=activation,
                confirmation=text(confirmation, 8192),
                expected_handoff_sha256=expected_handoff_sha256,
            ),
        )

    def profiles(self):
        self._check_policy()
        return [p for p in self._route["profiles"] if self._owner("visible", p)]

    def status(self, profile):
        source = self._owner("status", profile)
        vals = {
            k: source[k]
            for k in (
                "managed",
                "profile",
                "profile_id",
                "phase",
                "activation",
                "valid_main",
            )
            if k in source
        }
        activities = []
        for binding in source.get("activities", []):
            row = self._row(binding)
            if row.get("role") == "Sub":
                row["assignment"] = None
                if binding.get("requested_partner"):
                    row.pop("requested_partner", None)
                    try:
                        a = self._assignment(binding)
                        identity = dict(binding, workspace_id=source.get("workspace_id"),
                                        profile_id=source.get("profile_id"))
                        with self._member(profile, identity) as (store, access):
                            row["assignment"] = store.status(
                                access, a["assignment"], a["generation"]
                            )
                    except (OSError, ValueError, TypeError, KeyError):
                        # One unavailable or withdrawn partner must not disclose
                        # its identity or prevent inspection of other activities.
                        pass
            activities.append(row)
        vals["activities"] = activities
        if source.get("main_dialogue_available"):
            vals["main"] = next((r["thread"] for r in activities if r["role"] == "Main"
                                and r["activation"] == source["activation"]), None)
        for k in ("allowed_actions", "observed_at_utc", "shutdown_progress", "study_setting_receipts", "main_dialogue_available"):
            if k in source:
                vals[k] = source[k]
        return vals

    def overview(self):
        rows = []
        for profile in self.profiles():
            try:
                rows.append(self.status(profile))
            except WorkbenchError:
                if self._owner("visible", profile):
                    rows.append(
                        dict(
                            profile=profile,
                            phase="UNKNOWN",
                            observed_at_utc=_now(),
                            activities=[],
                        )
                    )
        return rows

    def capabilities(self, profile):
        """Project this principal's current Profile and admitted runtime settings."""
        state = self.status(profile)
        can_start = (state.get("phase") == "OPEN" and state.get("valid_main") is True
                     and "connect" in state.get("allowed_actions", ()))
        settings_policy = (self._route.get("study_settings", {})
                           if state.get("study_setting_receipts") is True else {})
        default = None
        if can_start and self._route.get("affiliations"):
            try:
                default = self._affiliation_preferences(profile, state)
            except (ValueError, OSError):
                pass  # The route may allow selection without granting preference discovery.
        return {
            "schema": "wb.managed-study-capabilities.v1",
            "profile": state["profile"],
            "profile_id": state.get("profile_id"),
            "activation": state.get("activation"),
            "phase": state.get("phase", "UNKNOWN"),
            "observed_at": state.get("observed_at_utc", _now()),
            "can_start": can_start,
            "main_context_inheritance": bool(state.get("main_dialogue_available") and
                                             profile in self._route.get("main_targets", {})),
            "roles": {
                "ordinary": self._route.get("origin") != "main",
                "affiliated": bool(self._route.get("affiliations")),
                "global_guest": bool(self._route.get("global_guests", {}).get("profiles", {}).get(profile)),
                "manage_affiliations": ("manage-affiliations" in state.get("allowed_actions", ())
                                        and bool(self._route.get("affiliations"))),
                "profile_default": default is not None,
                "default_available": default is not None and not default.get("default_unavailable"),
            },
            "settings": {
                "source": "operator_policy",
                "provider": self._route["provider"],
                "model": self._route["model"],
                "effort": settings_policy.get("default_effort"),
                "choices": settings_policy.get("models", {}),
                "mutable": ["new_study"] if settings_policy else [],
                "native_readback": "checked_on_start" if settings_policy else "unavailable",
            },
        }

    @staticmethod
    def _row(binding):
        return {
            k: binding[k]
            for k in (
                "profile",
                "role",
                "thread",
                "session",
                "activation",
                "state",
                "task",
                "operation",
                "requested_partner",
                "native_state",
                "origin",
                "observation_source",
                "main_context",
                "observed_at_utc",
                "endpoint",
            )
            if k in binding
        }

    def _sub(self, profile, scope):
        b = self._action(profile, "attach", **scope)
        require(
            b.get("role") == "Sub",
            "managed_sub_required",
            "Select a managed Sub for this operation.",
        )
        return b

    def _visible_binding(self, profile, scope, *, sub_only=False):
        state = self._owner("status", profile)
        binding = next(
            (
                b
                for b in state.get("activities", [])
                if all(b.get(k) == v for k, v in scope.items())
                and (
                    not sub_only
                    or b.get("role") == "Sub"
                    and b.get("principal") == self.principal
                )
            ),
            None,
        )
        require(
            binding is not None,
            "managed_unavailable",
            "No visible binding matches this activation and destination.",
        )
        return dict(binding, workspace_id=state.get("workspace_id"),
                    profile_id=state["profile_id"], profile=profile)

    def _member(self, profile, b):
        if (b.get("requested_partner") or "").startswith("P-"):
            require(
                "global_guests" in self._route,
                "guest_unavailable",
                "No current Global guest owner route.",
            )
            return _global_guest.GlobalGuest(self, profile, b)
        a = self._route.get("affiliations")
        require(
            a is not None,
            "partner_unavailable",
            "The local operator has not admitted a partner resolver.",
        )
        workspace_key = str(self._profiles.workspace)
        profile_key = profile
        if a.get("identity_mode") == "session-owner":
            workspace_key = text(b.get("workspace_id"), 160)
            profile_key = text(b.get("profile_id"), 160)
        helper = _affiliation_module(a)
        return helper.affiliated_session(
            a["policy"],
            workspace=workspace_key,
            profile=profile_key,
            activation=b["activation"],
            sub=b["thread"],
            caller=self._route["caller"],
            destination=self._route["endpoint"],
            principal=self.principal,
        )

    def partners(self, profile):
        st = self._owner("status", profile)
        if not st.get("valid_main") or st.get("phase") != "OPEN":
            return []
        rows = []
        binding = dict(activation=st["activation"], thread=self._route["caller"],
                       workspace_id=st.get("workspace_id"), profile_id=st.get("profile_id"))
        if self._route.get("affiliations"):
            try:
                with self._member(profile, binding) as (store, access):
                    rows.extend(
                        dict(r, kind="affiliated") for r in store.roster(access)
                    )
            except (ValueError, OSError):
                pass
        if self._route.get("global_guests", {}).get("profiles", {}).get(profile):
            try:
                with _global_guest.GlobalGuest(self, profile, binding) as (
                    store,
                    access,
                ):
                    rows.extend(store.roster(access))
            except (ValueError, OSError):
                pass
        self._check_policy(profile)
        return rows

    @contextmanager
    def _affiliation_guard(self, profile, activation):
        try:
            with self._owner("affiliation_guard", profile, activation, self._route["endpoint"]) as binding:
                with self._member(profile, binding) as owners:
                    yield owners
        except WorkbenchError:
            raise
        except (ValueError, OSError, TypeError, KeyError):
            raise WorkbenchError("affiliation_refused", "The current owners did not admit this local affiliation operation.") from None

    def affiliations(self, profile, activation):
        with self._affiliation_guard(profile, activation) as (store, access):
            result = {"affiliations": store.roster(access, membership_revision=True)}
            try:
                result["preferences"] = store.preferences(access)
            except ValueError:
                pass
            return result

    def _affiliation_preferences(self, profile, state):
        subject = dict(activation=state["activation"], thread=self._route["caller"],
                       workspace_id=state.get("workspace_id"), profile_id=state.get("profile_id"))
        with self._member(profile, subject) as (store, access):
            require(callable(getattr(store, "preferences", None)), "unsupported_capability",
                    "The Affiliation owner does not yet expose Profile preferences.")
            return store.preferences(access)

    def set_affiliation_preferences(self, profile, activation, operation, expected, default, labels, decision):
        native_id(operation)
        with self._affiliation_guard(profile, activation) as (store, access):
            key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"wb.profile-affiliation:{access.profile}:{activation}:{operation}:preferences"))
            return {"operation": operation, **store.set_preferences(access, key, expected, default, labels, decision)}

    def register_affiliated(self, profile, activation, operation, foundation, foundation_version, topic, description, decision):
        native_id(operation)
        with self._affiliation_guard(profile, activation) as (store, access):
            # Two durable receipts use separate stable keys so a failed edge
            # write can be resumed without creating a second individual.
            identity = f"wb.profile-affiliation:{access.profile}:{activation}:{operation}"
            created = store.create(access, str(uuid.uuid5(uuid.NAMESPACE_URL, identity + ":create")),
                                   foundation, foundation_version, topic, description, decision)
            key = str(uuid.uuid5(uuid.NAMESPACE_URL, identity + ":membership"))
            try:
                membership = store.membership(access, key, created["individual"], True, 0, decision)
            except (ValueError, OSError):
                return {"operation": operation, "state": "INDIVIDUAL_CREATED", **created}
            return {"operation": operation, "state": "ENROLLED", **created, "membership": membership}

    def set_membership(self, profile, activation, operation, individual, active, expected, decision):
        native_id(operation)
        with self._affiliation_guard(profile, activation) as (store, access):
            key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"wb.profile-affiliation:{access.profile}:{activation}:{operation}:edge"))
            return {"operation": operation, **store.membership(access, key, individual, active, expected, decision)}

    def _select_settings(self, profile, requested):
        self._check_policy(profile)
        policy = self._route.get("study_settings")
        if requested is None and policy is None:
            return None
        require(policy is not None, "unsupported_setting",
                "This Profile's operator has not admitted a choice of study settings.")
        require(self._owner("status", profile).get("study_setting_receipts") is True,
                "unsupported_setting", "The current Session owner cannot retain an exact settings receipt.")
        requested = {} if requested is None else requested
        fields(requested, (), ("model", "effort"))
        model = opaque_id(requested.get("model", self._route["model"]))
        require(model in policy["models"], "unsupported_setting", "The model is outside the operator's admitted choices.")
        choices = policy["models"][model]
        effort = requested.get("effort")
        if "effort" in requested:
            opaque_id(effort)
        elif model == self._route["model"]:
            effort = policy.get("default_effort")
        if effort is None and len(choices) == 1:
            effort = choices[0]
        require(effort in choices or (effort is None and not choices),
                "unsupported_setting", "The requested model or reasoning is outside the operator's admitted choices.")
        return {"requested": requested, "model": model, "effort": effort,
                "provider": self._route["provider"]}

    def open(self, profile, activation, operation, task, *, partner=None, settings=None, requesting_scope=None):
        native_id(operation)
        execution = self._select_settings(profile, settings)
        req = dict(
            operation=operation,
            activation=activation,
            endpoint=self._route["endpoint"],
            origin=self._route.get("origin", "operator"),
            task=text(task, 8192),
        )
        selectors = self._route.get("profile_context", {}).get(profile)
        if selectors:
            req["context_admission"] = _study_context.digest(encoded(selectors))
        if execution is not None:
            req["settings_sha256"] = _study_context.digest(encoded(execution))
        if partner == "profile-default":
            current = self._owner("status", profile)
            require(current.get("activation") == activation and current.get("phase") == "OPEN" and current.get("valid_main") is True,
                    "managed_destination_changed", "Refresh the current Profile before selecting its default.")
            try:
                preference = self._affiliation_preferences(profile, current)
            except (ValueError, OSError):
                raise WorkbenchError("partner_unavailable", "The Profile default is unavailable.") from None
            require(not preference.get("default_unavailable"), "partner_unavailable",
                    "The Profile default was withdrawn. Choose a currently admitted partner or an ordinary study.")
            req["partner_selection"] = "profile-default"
            partner = preference["default"]
        if self._route.get("origin") == "main":
            require(isinstance(partner, str) and partner.startswith("A-"), "partner_unavailable",
                    "The Main command route admits a selected Affiliated individual.")
        if partner is not None:
            require(
                any(
                    (r.get("individual") or r.get("guest")) == partner
                    for r in self.partners(profile)
                ),
                "partner_unavailable",
                "Selected partner is unavailable.",
            )
            req["requested_partner"] = opaque_id(partner)
        op = self._action(profile, "reserve", **req)
        broker, cwd = self._location(op)

        def launch():
            self._owner(
                "route_uid", profile, self._route["endpoint"], self._route["worker_uid"]
            )
            broker.mkdir(mode=0o700)
            self._context(profile, broker, initialize=True)
            if op.get("main_context"):
                if self.uses_saved_rule_rows and requesting_scope is None:
                    self._seal(broker, "notebook-exclusive.json", {"operation": operation})
                turns = self._main_dialogue(profile, op, execution)
                self._seal(broker, "main-baseline.json", {"parent": op["main_context"]["parent"],
                                                         "through": turns[-1]["id"] if turns else None,
                                                         "turns": turns})
            cwd.mkdir(mode=0o700)
            if os.geteuid() != self._route["worker_uid"]:
                os.chown(cwd, self._route["worker_uid"], -1)
            if execution is None:
                return self._worker().launch(str(cwd))
            started = self._worker().launch(str(cwd), settings=execution)
            observed = started.pop("settings")
            self._seal(broker, "study-settings.json", {**execution, "observed_at_start": observed})
            return started

        if op["state"] == "RESERVED":
            op = self._dispatch(profile, operation, launch, requesting_scope)
        if op["state"] == "ACCEPTED":
            op = self._action(profile, "register", operation=operation, **op["result"])
        if op["state"] != "REGISTERED":
            return self._receipt(op)
        scope = self._scope(activation, op["thread"], op["session"])
        if op.get("main_context"):
            retained = self._visible_binding(profile, scope, sub_only=True)
            if retained["state"] != "ACTIVE":
                return self._row(retained)
        if partner is not None:
            with self._guard(profile, scope, "connect") as b, self._member(
                profile, b
            ) as (store, access):
                record = store.assign(access, operation, partner, task)
                self._seal(broker, "partner.json", record)
        return self.attach(profile, activation, op["thread"], op["session"])

    @contextmanager
    def _guard(self, profile, scope, action, *, settled_operation=None):
        try:
            if settled_operation is not None and callable(getattr(self._profiles._helper, "managed_result_guard", None)):
                guard = self._owner("result_guard", profile, scope, settled_operation)
            else:
                guard = self._owner("bound_guard", profile, scope, action)
            with guard as b:
                require(
                    b.get("role") == "Sub",
                    "managed_sub_required",
                    "Select a managed Sub.",
                )
                yield b
        except WorkbenchError:
            raise
        except (ValueError, TypeError, KeyError, OSError):
            raise WorkbenchError(
                "managed_unavailable",
                "Managed binding or downstream grant unavailable.",
            ) from None

    def _context(self, profile, broker, *, initialize=False):
        selectors = self._route.get("profile_context", {}).get(profile, [])
        packet = _study_context.select(self._profiles, selectors)
        subject = [self.principal, profile, self._route["endpoint"], self._route["provider"], self._route["model"]]
        evidence = {
            "admission": _study_context.digest(encoded([*subject, selectors])),
            "packet": (
                None if packet is None else _study_context.digest(packet.encode())
            ),
        }
        if profile in self._route.get("refresh_profile_context", ()):
            scope = [{key: value for key, value in selector.items() if key not in ("source_sha256", "section_sha256")}
                     for selector in selectors]
            evidence["refresh_scope"] = _study_context.digest(encoded([*subject, scope]))
        path = broker / "profile-context.json"
        if initialize:
            self._seal(broker, path.name, evidence)
        elif path.exists():
            previous = json.loads(read_regular(path, 8192))
            require(
                previous == evidence or bool(evidence.get("refresh_scope") and
                                             evidence["refresh_scope"] == previous.get("refresh_scope")),
                "managed_context_changed",
                "This Sub history has a different approved context. Open a freshly admitted investigation.",
            )
        else:
            require(
                packet is None,
                "managed_context_changed",
                "Existing investigation has no approved source binding.",
            )
        return packet

    def _main_dialogue(self, profile, binding, settings):
        parent = binding["main_context"]["parent"]
        target = self._route.get("main_targets", {}).get(profile, {})
        require(target.get("thread") == parent and (settings is None or settings["model"] == self._route["model"]),
                "managed_destination_changed", "Main dialogue requires its pinned parent and admitted model.")
        self._worker().verify_main_entry(parent, target["session"], target["cwd"])
        turns = []
        for turn in self._pages("turns", parent):
            if turn["status"] != "completed":
                continue
            require(turn.get("itemsView") == "full" and isinstance(turn.get("items"), list),
                    "managed_context_changed", "A completed Main Turn is missing its original items.")
            messages = []
            for item in turn["items"]:
                if item["type"] == "userMessage":
                    first = item.get("content", [])[:1]
                    messages.extend({"role": "user", "text": part["text"]} for part in first if part["type"] == "text")
                elif item["type"] == "agentMessage" and item.get("phase") in (None, "final_answer"):
                    messages.append({"role": "assistant", "text": item["text"]})
            turns.append({"id": turn["id"], "messages": messages})
        return turns

    def _dialogue_update(self, profile, binding, broker, settings):
        baseline = json.loads(read_regular(broker / "main-baseline.json", 4 << 20))
        require(baseline["parent"] == binding["main_context"]["parent"], "managed_context_changed",
                "The saved dialogue belongs to a different parent.")
        current = self._main_dialogue(profile, binding, settings)
        def after(rows, cutoff):
            if cutoff is None:
                return rows
            for index, row in enumerate(rows):
                if row["id"] == cutoff:
                    return rows[index + 1:]
            raise WorkbenchError("managed_context_changed", "Reconcile the missing completed Main cutoff.")
        turns = baseline["turns"] + after(current, baseline["through"])
        # A previous submission can have reached the worker even if the caller lost its reply.
        history = list(self._pages("items", binding["thread"])) if any(broker.glob("*.input.json")) else []
        for item in reversed(history):
            message = item["item"]
            if message["type"] != "userMessage" or not message.get("clientId"):
                continue
            path = broker / (native_id(message["clientId"]) + ".input.json")
            if path.exists():
                proof = json.loads(read_regular(path, 65536))
                if proof.get("main_through"):
                    require(proof["native_input_sha256"] == _study_context.digest(encoded(message["content"])),
                            "delivery_unverified", "The earlier dialogue delivery changed.")
                    turns = after(turns, proof["main_through"])
                    break
        if not turns:
            return None, None
        return encoded({"schema": "wb.main-dialogue.v1", "parent": baseline["parent"], "turns": turns}).decode(), turns[-1]["id"]

    def _assignment(self, b):
        if not b.get("requested_partner"):
            return None
        root, _ = self._location(b)
        return json.loads(read_regular(root / "partner.json", 8192))

    @staticmethod
    def _study_settings(broker, binding):
        expected = binding.get("settings_sha256")
        try:
            value = json.loads(read_regular(broker / "study-settings.json", 8192))
        except WorkbenchError as error:
            if getattr(error, "io_errno", None) != errno.ENOENT:
                raise
            require(expected is None, "managed_setting_mismatch", "The study settings receipt is unavailable.")
            return None
        keys = ("requested", "model", "provider", "effort")
        fields(value, (*keys, "observed_at_start"))
        actual = _study_context.digest(encoded({key: value[key] for key in keys}))
        require(actual == expected, "managed_setting_mismatch", "The study settings receipt differs from its binding.")
        return value

    def _admitted_study_settings(self, broker, binding):
        stored = self._study_settings(broker, binding)
        if stored is not None:
            choices = self._route.get("study_settings", {}).get("models", {}).get(stored["model"])
            require(choices is not None and (stored["effort"] in choices or
                                             (stored["effort"] is None and not choices)),
                    "unsupported_setting", "This study's pinned settings are no longer admitted.")
        return stored

    def attach(self, profile, activation, thread, session):
        scope = self._scope(activation, thread, session)
        with self._guard(profile, scope, "connect") as b:
            broker, cwd = self._location(b)
            self._context(profile, broker)
            row = self._row(b)
            settings = self._verify_sub(b, broker, cwd, admission=True)[1]
            if settings is not None:
                row["settings"] = settings
            a = self._assignment(b)
            row["assignment"] = None
            if a:
                with self._member(profile, b) as (store, access):
                    row["assignment"] = store.status(
                        access, a["assignment"], a["generation"]
                    )
            return row

    def observe(self, profile, activation, thread, session):
        scope = self._scope(activation, thread, session)
        b = self._visible_binding(profile, scope)
        try:
            if b["role"] == "Main":
                target = self._route.get("main_targets", {}).get(profile, {})
                require(
                    target.get("thread") == thread and target.get("session") == session,
                    "managed_unavailable",
                    "Main has no admitted native observer.",
                )
                state = self._worker().verify(thread, session, target["cwd"])
            else:
                state, _ = self._verify_sub(b, *self._location(b))
            if state == "idle" and not self._worker().loaded(thread):
                state = "notLoaded"
        except (OSError, WorkbenchError):
            state = "unknown"
        self._visible_binding(profile, scope)
        return {
            "thread": thread,
            "session": session,
            "state": state,
            "observed_at": _now(),
            "source": "native_snapshot",
        }

    def _verify_sub(self, b, broker, cwd, *, admission=False):
        read_settings = self._admitted_study_settings if admission else self._study_settings
        settings = read_settings(broker, b)
        extra = {"settings": settings} if settings is not None else {}
        return self._worker().verify(b["thread"], b["session"], str(cwd), **extra), settings

    @staticmethod
    def _receipt(op):
        result = {
            k: op[k]
            for k in ("operation", "kind", "state", "activation", "thread", "session")
            if k in op
        }
        if result.get("state") == "EXECUTING":
            result["acceptance_unknown"] = True
        if op.get("kind") in ("reserve", "submit") and type(op.get("result")) is dict:
            result.update(
                {
                    k: v
                    for k, v in op["result"].items()
                    if k in ("thread", "session", "turn")
                }
            )
        return result

    def records(self, profile, activation, thread, session, limit=20, *, notebook=None):
        config = self.notebook_policy(profile)
        if config is not None:
            from .notebook_rules import select_policy
            fields(notebook, ("path", "revision"))
            active = select_policy(config, path=notebook["path"])
            target = self._scope(activation, thread, session)
            self._action(profile, "records", **target, limit=limit)
            with self._guard(profile, target, "status") as binding:
                broker, _ = self._location(binding)
                # Origin-owned aliases include sends performed in an execution Sub.
                operations = []
                for item in broker.glob("notebook-*.json"):
                    op = item.name[len("notebook-"):-len(".json")]
                    if not re.fullmatch(r"[a-f0-9-]{36}", op):
                        continue
                    receipt = self._notebook_receipt(broker, op)
                    if receipt["notebook"] == active["id"]:
                        operations.append((item.stat().st_mtime_ns, op))
            records = []
            for _, op in sorted(operations, reverse=True)[:limit]:
                try:
                    record = self._action(profile, "lookup", operation=op)
                except WorkbenchError as error:
                    if error.code != "managed_unavailable":
                        raise
                    # An alias may be durable before its owner accepts the turn.
                    records.append({"operation": op, "kind": "submit", "state": "UNCONFIRMED"})
                    continue
                if record["kind"] == "submit":
                    records.append({k: record[k] for k in ("operation", "kind", "state")})
            return {"records": records}
        return self._action(
            profile, "records", **self._scope(activation, thread, session), limit=limit
        )

    def inspect_return(self, profile, activation, thread, session, retirement):
        """Read the exact frozen handoff from its currently authorized receiving Main."""
        return self._action(profile, "inspect-return", **self._scope(activation, thread, session),
                            retirement=native_id(retirement))

    def lookup(self, profile, operation):
        op = self._action(profile, "lookup", operation=native_id(operation))
        proj = self._receipt(op)
        if op.get("state") == "RETIRED" and op.get("evidence"):
            doc = self._read_pin(op["evidence"])
            proj["summary"] = self._read_pin(doc["completion"])["summary"]
            proj["resource_scope"] = doc["resource_scope"]
        return proj

    def submit(self, profile, activation, thread, session, operation, request):
        return self._submit(profile, activation, thread, session, operation, build_request(request))

    def submit_selected_cells(self, profile, activation, thread, session, operation, message, context):
        """Use the expanded request only after the dedicated broker admits a cell selection."""
        from .managed_broker import NOTEBOOK_CELL_CONTEXT_BYTES

        selected = ExpandedRequest(text(message, 16384), (text(context, NOTEBOOK_CELL_CONTEXT_BYTES),))
        return self._submit(profile, activation, thread, session, operation, selected)

    def notebook_policy(self, profile):
        return self._route.get("notebook_rules", {}).get(profile)

    def submit_notebook(self, profile, activation, thread, session, operation, message, context, origin):
        require(self.notebook_policy(profile) is not None, "notebook_unavailable",
                "Commission this notebook for the selected Profile first.")
        spec = ExpandedRequest(message, (context,) if context else ())
        require(callable(getattr(self._profiles._helper, "managed_notebook_effect", None)), "notebook_unavailable",
                "Update the managed Session owner to support notebook worker admission.")
        native_id(operation)
        target = self._scope(activation, thread, session)
        with self._guard(profile, target, "submit") as binding:
            broker, _ = self._location(binding)
            try:
                notebook = self._notebook(self.notebook_policy(profile), origin, profile, binding, broker)
                packet = notebook.packet(eager=True)
            except WorkbenchError as error:
                raise WorkbenchError("notebook_preflight", error.message) from error
            edition = _study_context.digest(encoded(packet))
            settings = self._admitted_study_settings(broker, binding)
            partner = binding.get("requested_partner")
            direct = False
            if (broker / "notebook-exclusive.json").exists():
                generation = {"notebook": notebook.identity, "edition": edition}
                file = broker / "notebook-generation.json"
                if not file.exists():
                    self._seal(broker, file.name, generation)
                direct = json.loads(read_regular(file)) == generation
        # A registered worker per notebook edition keeps withdrawn input out
        # of native history. The initiating Sub and its other clients stay live.
        subject = [profile, activation, thread, session, notebook.identity, edition]
        reserve = str(uuid.uuid5(uuid.NAMESPACE_URL, encoded(subject).decode()))
        receipt_name = "notebook-" + operation + ".json"
        locator = {k: origin[k] for k in ("path", "revision")}
        intent = _study_context.digest(encoded([subject, locator, spec.sha256]))
        selected = self._notebook_receipt(broker, operation)
        if selected is None:
            self._seal(broker, "notebook-intent-" + operation + ".json", {"intent": intent})
            opened = target if direct else self.open(profile, activation, reserve, "Notebook rule investigation",
                               partner=partner, settings=settings["requested"] if settings else None, requesting_scope=target)
            require(opened.get("thread") and opened.get("session"), "notebook_worker_pending",
                    "Reconcile the registered notebook worker before sending the request.")
            selected = {"thread": opened["thread"], "session": opened["session"], "intent": intent,
                        "notebook": notebook.identity, "origin": locator, "edition": edition}
            self._seal(broker, receipt_name, selected)
        require(selected["intent"] == intent, "notebook_operation_conflict",
                "The original request belongs to a different notebook revision or input.")
        result = self._submit(profile, activation, selected["thread"], selected["session"], operation, spec, origin,
                              expected_edition=edition, requesting_scope=target)
        return {**result, "thread": thread, "session": session, "execution_thread": selected["thread"],
                "notebook_revision": notebook.revision}

    @staticmethod
    def _notebook_receipt(broker, operation):
        path = broker / ("notebook-" + native_id(operation) + ".json")
        try:
            return json.loads(read_regular(path, 16384))
        except WorkbenchError as error:
            if getattr(error, "io_errno", None) != errno.ENOENT:
                raise
            return None

    def _notebook(self, policy, origin, profile, binding, broker):
        from .notebook_rules import NotebookRules, select_policy
        actual = self._admitted_study_settings(broker, binding) or self._route
        def permitted(path):
            workspace = self._profiles.workspace
            self._profiles._helper.local(workspace, str(path.relative_to(workspace)), self._profiles._config)
        rows = None
        if origin is not None and self.uses_saved_rule_rows:
            fields(origin, ("path", "revision", "saved_rule_rows"))
            rows = origin["saved_rule_rows"]
            require(type(rows) is list, "notebook_origin", "Expected authenticated saved Rule Cell rows.")
            origin = {k: origin[k] for k in ("path", "revision")}
        return NotebookRules(select_policy(policy, path=origin["path"] if origin else None), origin,
                             profile=profile, recipient=binding.get("requested_partner") or "ordinary",
                             model=actual["model"], provider=actual["provider"], check_path=permitted,
                             saved_rule_rows=rows)

    def _submit(self, profile, activation, thread, session, operation, spec, origin=None, *, expected_edition=None, requesting_scope=None):
        policy = self.notebook_policy(profile)
        require((policy is None) == (origin is None), "notebook_origin",
                "Send the saved rule revision from the commissioned notebook.")
        scope = self._scope(activation, thread, session)
        try:
            existing = self._action(profile, "lookup", operation=native_id(operation))
        except WorkbenchError:
            existing = None
        if existing and existing.get("state") != "PREPARED":
            # An exact replay can refer to a retired Sub. The owner's record
            # reader checks the original role, principal and history revision
            # without reopening it or admitting a private Main submission here.
            self._action(profile, "records", **scope, limit=1)
        else:
            with self._guard(profile, scope, "submit") as b:
                broker, _ = self._location(b)
                require(policy is not None or not any((broker / name).exists() for name in
                        ("notebook-history.json", "notebook-exclusive.json")), "notebook_origin",
                        "This worker belongs to a rule-aware notebook.")
                self._context(profile, broker)
                self._admitted_study_settings(broker, b)
                if policy is not None:
                    self._notebook(policy, origin, profile, b, broker).packet(eager=True)
                assignment = self._assignment(b)
                if assignment:
                    with self._member(profile, b) as (store, access):
                        key, gen = assignment["assignment"], assignment["generation"]
                        store.context(access, key, gen)
                        require(
                            store.status(access, key, gen)["state"]
                            in ("PREPARED", "ACTIVE"),
                            "partner_pending",
                            "Reconcile the partner's original operation before submitting again.",
                        )
        locator = {k: origin[k] for k in ("path", "revision")} if origin is not None else None
        request_digest = _study_context.digest(encoded([spec.sha256, locator])) if origin is not None else spec.sha256
        op = self._action(
            profile,
            "submit",
            **scope,
            operation=native_id(operation),
            payload_sha256=request_digest
        )
        if op["state"] != "PREPARED":
            return self._receipt(op)
        b = self._sub(profile, scope)
        _, cwd = self._location(b)

        def send():
            self._owner(
                "route_uid", profile, scope["endpoint"], self._route["worker_uid"]
            )
            native = self._worker()
            broker, _ = self._location(b)
            require(policy is not None or not any((broker / name).exists() for name in
                    ("notebook-history.json", "notebook-exclusive.json")), "notebook_origin",
                    "This worker belongs to a rule-aware notebook.")
            shared = self._context(profile, broker)
            settings = self._admitted_study_settings(broker, b)

            dialogue, through = (self._dialogue_update(profile, b, broker, settings)
                                 if b.get("main_context") else (None, None))
            def start_turn(value, sources):
                supplied = value.native_input()
                self._seal(broker, operation + ".input.json", {
                    "operation": operation,
                    "request_sha256": request_digest,
                    "native_input_sha256": _study_context.digest(encoded(supplied)),
                    **({"main_through": through} if through else {}),
                    "sources": [{"kind": kind, "bytes": len(item["text"].encode()),
                                 "sha256": _study_context.digest(item["text"].encode())}
                                for kind, item in zip(sources, supplied, strict=True)],
                })
                extra = {"settings": settings} if settings is not None else {}
                return native.begin_turn(thread, session, str(cwd), operation, value, **extra)
            chosen = (
                type(spec)(spec.message, (shared, *spec.context))
                if shared is not None
                else spec
            )
            sources = ["instruction", *(["profile_context"] if shared is not None else []),
                       *(["selected_context"] * len(spec.context))]
            if dialogue is not None:
                chosen = ExpandedRequest(chosen.message, (*chosen.context, dialogue))
                sources.append("main_dialogue")
            if policy is not None:
                notebook = self._notebook(policy, origin, profile, b, broker)
                packet = notebook.packet(eager=True)
                require(_study_context.digest(encoded(packet)) == expected_edition, "notebook_changed",
                        "The admitted notebook inputs changed before dispatch.")
                # A managed native Sub has one persistent history. Bind disclosures
                # immutably before its first effect, including an empty set.
                self._seal(broker, "notebook-history.json", {
                    "notebook": notebook.identity, "origin": locator,
                    "documents": [[r["id"], r["edition"]] for r in notebook.inventory]})
                chosen = ExpandedRequest(chosen.message, (*chosen.context, encoded(packet).decode()))
                sources.append("notebook_rules")
            a = self._assignment(b)
            if not a:
                return start_turn(chosen, sources)
            with self._member(profile, b) as (store, access):
                key, gen = a["assignment"], a["generation"]
                actual = {}

                def deliver(packet):
                    merged = type(chosen)(spec.message, (encoded(packet).decode(), *chosen.context))
                    native_result = start_turn(merged, [sources[0], "affiliation_packet", *sources[1:]])
                    self._check_input(native_result, operation, merged)
                    actual.update(native_result)
                    return {
                        "runtime": native_result["turn"],
                        "digest": packet["digest"],
                    }

                state = store.status(access, key, gen)["state"]
                if state == "PREPARED":
                    store.dispatch(access, operation, key, gen, deliver)
                else:
                    store.effect(access, key, gen, deliver)
                require(
                    "turn" in actual,
                    "delivery_unverified",
                    "Previous affiliation dispatch needs original-operation recovery.",
                )
                return actual

        accepted = self._dispatch(profile, operation, send, requesting_scope)
        return self._receipt(accepted)

    def _pages(self, which, thread, turn=None):
        # These native releases advertise paginated history even when the
        # local backend rejects list_turns. Read only the already verified Sub.
        data = (
            self._worker()
            ._call("thread/read", {"threadId": thread, "includeTurns": True})
            .get("thread", {})
        )
        rows = data.get("turns")
        require(
            data.get("id") == thread
            and type(rows) is list
            and len(encoded(rows)) <= 1048576,
            "native_observation_unavailable",
            "Sub-local history is missing or exceeds the observation window.",
        )
        for row in rows:
            if which == "turns":
                yield row
            elif turn is None or row.get("id") == turn:
                require(
                    row.get("itemsView") == "full" and type(row.get("items")) is list,
                    "native_observation_unavailable",
                    "Complete original native Turn unavailable.",
                )
                for item in row["items"]:
                    yield {"turnId": row["id"], "item": item}

    def _check_input(self, result, operation, spec):
        deadline = time.monotonic() + 1.0
        while True:
            try:
                entries = [
                    r["item"]
                    for r in self._pages("items", result["thread"], result["turn"])
                    if r.get("turnId") == result["turn"]
                    and r.get("item", {}).get("type") == "userMessage"
                    and r["item"].get("clientId") == operation
                ]
            except WorkbenchError as error:
                if error.code != "native_rejected":
                    raise
                entries = []
            if entries or time.monotonic() >= deadline:
                break
            time.sleep(0.025)
        require(
            len(entries) == 1 and entries[0].get("content") == spec.native_input(),
            "delivery_unverified",
            "Exact submitted native input was not observed.",
        )

    def _read_pin(self, ref):
        rel = Path(ref["path"])
        require(
            not rel.is_absolute() and ".." not in rel.parts,
            "managed_receipt_changed",
            "Invalid owner evidence reference.",
        )
        raw = read_regular(self._profiles.workspace / rel, 1048576)
        require(
            hashlib.sha256(raw).hexdigest() == ref["sha256"],
            "managed_receipt_changed",
            "Owner evidence differs.",
        )
        return json.loads(raw)

    def _seal(self, root, filename, data):
        """Publish immutable evidence once even when two readers finish the same turn."""
        raw = encoded(data)
        path = no_links(root / filename)
        temp = root / ("." + str(uuid.uuid4()))
        try:
            with temp.open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(temp, path)
            except FileExistsError:
                pass
        finally:
            temp.unlink(missing_ok=True)
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        require(
            read_regular(path) == raw,
            "managed_receipt_changed",
            "Existing immutable evidence differs.",
        )
        return dict(
            path=str(path.relative_to(self._profiles.workspace)),
            sha256=hashlib.sha256(raw).hexdigest(),
        )

    def result(self, profile, activation, thread, session, operation, *, notebook=None):
        scope = self._scope(activation, thread, session)
        policy = self.notebook_policy(profile)
        if policy is not None:
            from .notebook_rules import select_policy
            fields(notebook, ("path", "revision"))
            active = select_policy(policy, path=notebook["path"])
            binding = self._visible_binding(profile, scope, sub_only=True)
            selected = self._notebook_receipt(self._location(binding)[0], operation)
            if selected:
                require(active["id"] == selected["notebook"], "notebook_origin",
                        "Read this result from its originating notebook.")
                self._action(profile, "records", **scope, limit=1)
                thread, session = selected["thread"], selected["session"]
                scope = self._scope(activation, thread, session)
        else:
            require(notebook is None, "notebook_origin", "The notebook release is unavailable.")
        op = self._action(profile, "lookup", operation=native_id(operation))
        require(
            op.get("kind") == "submit"
            and all(op.get(k) == v for k, v in scope.items()),
            "request_not_authorized",
            "Request belongs to a different destination.",
        )
        b = self._visible_binding(profile, scope, sub_only=True)
        root, cwd = self._location(b)
        if policy is not None:
            marker = root / "notebook-history.json"
            if not marker.exists() and op["state"] not in ("PREPARED", "EXECUTING"):
                raise WorkbenchError("notebook_origin", "This study has no verified notebook origin.")
            if marker.exists():
                require(json.loads(read_regular(marker))["notebook"] == active["id"], "notebook_origin",
                        "Read this result from its originating notebook.")
        if op["state"] == "SETTLED":
            return self._read_result(profile, scope, op)
        if op["state"] not in ("ACCEPTED", "EXECUTING"):
            return dict(operation=operation, state=op["state"], messages=[])
        with self._owner("settlement_guard", profile, operation) as original:
            if original["state"] == "SETTLED":
                evidence = original["evidence"]
            else:
                evidence = self._freeze_result(original, scope, b, root, cwd, operation)
                if "path" not in evidence:
                    return evidence
        settled = self._action(
            profile, "settle", operation=operation, evidence=evidence
        )
        return self._read_result(profile, scope, settled)

    def _freeze_result(self, op, scope, b, root, cwd, operation):
        thread, session, activation = (
            scope["thread"],
            scope["session"],
            scope["activation"],
        )
        try:
            composed = json.loads(read_regular(root / (operation + ".input.json"), 65536))
        except WorkbenchError as error:
            if getattr(error, "io_errno", None) != errno.ENOENT:
                raise
            composed = None  # A study created before input receipts can still be read.
        if composed is not None:
            require(composed.get("operation") == operation and composed.get("request_sha256") == op.get("payload_sha256"),
                    "managed_receipt_changed", "Input receipt differs from the original operation.")
        self._verify_sub(dict(b, thread=thread, session=session), root, cwd)
        if op.get("result"):
            turn = op["result"]["turn"]
        else:
            observed = [
                r
                for r in self._pages("items", thread)
                if r.get("item", {}).get("type") == "userMessage"
                and r["item"].get("clientId") == operation
            ]
            if len(observed) != 1:
                return dict(operation=operation, state="EXECUTING", messages=[])
            turn = native_id(observed[0]["turnId"])
            content = observed[0]["item"].get("content", [])
            prefix = "Explicitly selected context:\n"
            require(
                content
                and all(
                    type(part) is dict and type(part.get("text")) is str
                    for part in content
                )
                and all(part["text"].startswith(prefix) for part in content[1:]),
                "delivery_unverified",
                "Cannot verify original native text.",
            )
            context = [part["text"][len(prefix) :] for part in content[1:]]
            if composed is not None:
                require(_study_context.digest(encoded(content)) == composed["native_input_sha256"],
                        "delivery_unverified", "Original native input differs from its composition receipt.")
            else:
                actual = build_request(dict(message=content[0]["text"], context=context))
                require(actual.native_input() == content, "delivery_unverified", "Original native input shape differs.")
            a = self._assignment(b)
            if a:
                with self._member(b["profile"], b) as (store, access):
                    packet = store.context(access, a["assignment"], a["generation"])
                    require(
                        context and encoded(packet).decode() == context[0],
                        "delivery_unverified",
                        "Previously selected affiliation packet differs.",
                    )
                context = context[1:]
            admitted = root / "profile-context.json"
            if composed is None and admitted.exists():
                shared_digest = json.loads(read_regular(admitted, 8192))["packet"]
                if shared_digest is not None:
                    require(
                        context
                        and _study_context.digest(context[0].encode()) == shared_digest,
                        "delivery_unverified",
                        "Original Profile context packet differs.",
                    )
                    context = context[1:]
            if composed is None:
                actual = build_request(dict(message=content[0]["text"], context=context))
                require(actual.sha256 == op.get("payload_sha256"), "delivery_unverified",
                        "Original selected request digest differs.")
            if a:
                with self._member(b["profile"], b) as (store, access):
                    key, gen = a["assignment"], a["generation"]
                    if store.status(access, key, gen)["state"] == "SUBMITTING":
                        store.observe(
                            access,
                            operation + "-observe",
                            key,
                            gen,
                            turn,
                            packet["digest"],
                        )
        row = next(
            (r for r in self._pages("turns", thread) if r.get("id") == turn), None
        )
        require(
            row is not None,
            "native_observation_unavailable",
            "Original native Turn was not observed.",
        )
        state = row.get("status")
        if state not in TERMINAL:
            return dict(operation=operation, state=state, messages=[], turn=turn,
                        input_evidence={"state": "native_ack_contents_unverified"})
        messages = []
        native_input = []
        for entry in self._pages("items", thread, turn):
            require(
                entry.get("turnId") == turn and not entry.get("outputDeferred"),
                "native_observation_unavailable",
                "The exact native output is unavailable.",
            )
            item = entry["item"]
            if item.get("type") == "userMessage" and item.get("clientId") == operation:
                native_input.append(item.get("content"))
            if item.get("type") == "agentMessage" and item.get("phase") in (
                None,
                "final_answer",
            ):
                messages.append(dict(text=text(item["text"], 262144, empty=True)))
        input_evidence = {"state": "unavailable"}
        if composed is not None:
            require(len(native_input) == 1 and _study_context.digest(encoded(native_input[0])) == composed["native_input_sha256"],
                    "delivery_unverified", "The completed Turn does not confirm the original native input.")
            input_evidence = {**composed, "state": "native_input_verified"}
        payload = dict(operation=operation, turn=turn, state=state, messages=messages, input_evidence=input_evidence)
        ref = self._seal(root, operation + ".result.json", payload)
        evidence = self._seal(
            root,
            operation + ".settlement.json",
            dict(
                schema="wb.managed-effect-settlement.v1",
                profile_id=b["profile_id"],
                activation=activation,
                operation=operation,
                endpoint=scope["endpoint"],
                disposition="completed",
                result=dict(thread=thread, session=session, turn=turn),
                readbacks=[ref],
            ),
        )
        return evidence

    def _read_result(self, profile, scope, op):
        # A receipt-read grant does not release the study payload. Recheck the
        # active managed destination (and affiliation when present) at release.
        with self._guard(profile, scope, "submit", settled_operation=op["operation"]) as b:
            broker = self._location(b)[0]
            self._context(profile, broker)
            marker = no_links(broker / "notebook-history.json")
            if marker.exists():
                retained = json.loads(read_regular(marker))
                policy = self.notebook_policy(profile)
                from .notebook_rules import select_policy
                require(policy is not None, "notebook_audience",
                        "The notebook release for this result is unavailable.")
                release = select_policy(policy, identity=retained["notebook"])
                if self.uses_saved_rule_rows:
                    from .notebook_rules import audience_files
                    actual = self._admitted_study_settings(broker, b) or self._route
                    files = audience_files(release, profile, b.get("requested_partner") or "ordinary",
                                           actual["model"], actual["provider"])
                    require(not files and not retained["documents"], "notebook_audience",
                            "The inline-only Notebook release changed.")
                else:
                    notebook = self._notebook(release, None, profile, b, broker)
                    require(all(pair in [[r["id"], r["edition"]] for r in notebook.inventory]
                                for pair in retained["documents"]), "notebook_audience",
                            "The original result used a document outside the current notebook release.")
            a = self._assignment(b)
            if a:
                with self._member(profile, b) as (store, access):
                    if b["state"] in ("AWAITING_PARENT", "RETIRED"):
                        verify = getattr(store, "authorize_retired_result", None)
                        require(callable(verify), "unsupported_capability",
                                "The current Agent owner cannot release retired study results.")
                        verify(access, a["assignment"], a["generation"])
                    else:
                        store.context(access, a["assignment"], a["generation"])
            report = self._read_pin(op["evidence"])
            return self._read_pin(report["readbacks"][0])

    def _resources(self, profile, scope, operation, shutdown):
        setting = self._route["retirement_scope"]
        if setting == "native-only":
            # This route enrolls only the native research Thread. It owns no
            # Notebook file/kernel, editable external document or external job.
            return {
                "scope": "native-only",
                "outstanding_jobs": [],
                "dirty_documents": [],
                "outstanding_assignments": [],
                "readbacks": [],
            }
        helper = pinned_module(
            setting["helper"]["path"],
            setting["helper"]["sha256"],
            "_wb_resource_settlement",
        )
        try:
            evidence = helper.verify_settlement(
                setting["policy"],
                workspace=str(self._profiles.workspace),
                profile=profile,
                principal=self.principal,
                operation=operation,
                shutdown=shutdown,
                **scope
            )
            fields(
                evidence,
                (
                    "outstanding_jobs",
                    "outstanding_assignments",
                    "dirty_documents",
                    "readbacks",
                ),
            )
            require(
                all(
                    evidence[k] == []
                    for k in (
                        "outstanding_jobs",
                        "outstanding_assignments",
                        "dirty_documents",
                    )
                )
                and type(evidence["readbacks"]) is list
                and 0 < len(evidence["readbacks"]) <= 32,
                "resources_pending",
                "Study resources have pending or unverified work.",
            )
            for ref in evidence["readbacks"]:
                self._read_pin(ref)
        except (OSError, ValueError, TypeError, KeyError):
            raise WorkbenchError(
                "resources_pending", "Study resources have pending or unverified work."
            ) from None
        return {**evidence, "scope": "enlisted-resources"}

    def retire(
        self, profile, activation, thread, session, operation, summary, *, shutdown=None
    ):
        scope = self._scope(activation, thread, session)
        summary = text(summary, 8192)
        intent = dict(**scope, operation=native_id(operation), confirmation=summary)
        if shutdown is not None:
            intent["shutdown"] = opaque_id(shutdown)
        b = self._visible_binding(profile, scope, sub_only=True)
        if b.get("requested_partner") and b["state"] not in ("AWAITING_PARENT", "RETIRED"):
            # Migration can leave preexisting bindings on an earlier owner.
            # Validate the selected settlement interface before changing phase
            # or asking the native authority to archive its worker.
            with self._member(profile, b) as (store, access):
                if (b.get("requested_partner") or "").startswith("P-"):
                    assignment = self._assignment(b)
                    store.check_settlement(
                        assignment["assignment"], assignment["generation"]
                    )
        op = self._action(profile, "retire-begin", **intent)
        if op["state"] in ("AWAITING_PARENT", "RETIRED"):
            return self._retirement_receipt(profile, b, operation, shutdown)
        broker, cwd = self._location(b)
        # A previous submit can still have accepted work. Resolve its original
        # Turn and freeze the terminal report before retiring its only writer.
        for entry in op.get("outstanding_operations", []):
            if entry.get("kind") == "submit":
                original_id = entry["operation"]
                if entry["state"] not in ("ACCEPTED", "EXECUTING"):
                    continue
                with self._owner("settlement_guard", profile, original_id) as original:
                    evidence = (original["evidence"] if original["state"] == "SETTLED" else
                                self._freeze_result(original, scope, b, broker, cwd, original_id))
                if "path" in evidence:
                    self._action(profile, "settle", operation=original_id, evidence=evidence)
        op = self._action(profile, "retire-begin", **intent)
        if op.get("outstanding_operations"):
            return self._receipt(op) | {"pending": "outstanding_operations"}
        try:
            with self._owner("retirement_guard", profile, operation) as guarded:
                evidence = self._retire_resources(
                    profile, scope, operation, shutdown, summary, guarded, broker, cwd
                )
                if "path" not in evidence:
                    return self._receipt(op) | evidence
        except WorkbenchError as error:
            if error.code == "resources_pending":
                return self._receipt(op) | {"pending": "resources"}
            raise
        self._action(profile, "retire-finish", operation=operation, evidence=evidence)
        return self._retirement_receipt(profile, b, operation, shutdown)

    def _retirement_receipt(self, profile, child, operation, shutdown):
        receipt = self.lookup(profile, operation)
        if not shutdown or receipt["state"] != "AWAITING_PARENT":
            return receipt
        parent = child["parent"]
        target = self._route.get("main_targets", {}).get(profile, {})
        if parent["principal"] != self.principal or target.get("thread") != parent["thread"]:
            return receipt
        from ._main_session import MainSession
        main = MainSession(self, profile, _original=(parent["activation"], parent["thread"], parent["session"]))
        carrier = str(uuid.uuid5(uuid.NAMESPACE_URL, encoded(["parking-intake", shutdown, operation]).decode()))
        # Only the selected, already-idle Main can process a consented shutdown return.
        # Polling the same retirement reconciles its original carrier after interruption.
        while True:
            try:
                existing = self._action(profile, "lookup", operation=carrier)
            except WorkbenchError:
                existing = None
            if existing is None or existing["state"] not in ("CANCELLED", "SETTLED"):
                break
            # A settled, unsuccessful intake can retry while the Sub is still awaiting its parent.
            if self.lookup(profile, operation)["state"] == "RETIRED":
                return self.lookup(profile, operation)
            carrier = str(uuid.uuid5(uuid.NAMESPACE_URL, "parking-intake-retry/" + carrier))
        if existing is None or existing["state"] == "PREPARED":
            if self._worker().verify(main.thread, main.session, main.cwd) != "idle":
                return dict(receipt, pending="parent_busy")
            main.submit(carrier, "Receive the finalized Sub reports for this coordinated Parking.", _parking=(shutdown, operation))
        main.result(carrier)
        return self.lookup(profile, operation)

    def _retire_resources(
        self, profile, scope, operation, shutdown, summary, b, broker, cwd
    ):
        activation, thread, session = (
            scope["activation"],
            scope["thread"],
            scope["session"],
        )
        self._resources(profile, scope, operation, shutdown)
        self._owner("route_uid", profile, scope["endpoint"], self._route["worker_uid"])
        native = self._worker()
        if not native.archived(thread, session, str(cwd)):
            observed, _ = self._verify_sub(b, broker, cwd)
            if observed not in ("idle", "notLoaded"):
                return {"pending": "native_worker"}
            native._call("thread/archive", {"threadId": thread})
        if native.loaded(thread) or not native.archived(thread, session, str(cwd)):
            return {"pending": "native_archive_readback"}
        # Remove traversal of the previously writable root by the dedicated
        # worker. The private/native route admits no untracked external jobs.
        desc = os.open(cwd, os.O_NOFOLLOW | os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fchown(desc, os.geteuid(), os.getegid())
            os.fchmod(desc, 0o700)
            st = os.fstat(desc)
            require(
                st.st_uid == os.geteuid() and stat.S_IMODE(st.st_mode) == 0o700,
                "worker_revocation_pending",
                "Old work root still accessible to the native worker.",
            )
        finally:
            os.close(desc)
        completion = self._seal(
            broker,
            operation + ".completion.json",
            dict(operation=operation, summary=summary),
        )
        a = self._assignment(b)
        if a:
            with self._member(profile, b) as (store, access):
                key, gen = a["assignment"], a["generation"]
                outcome = dict(
                    ref=completion["path"], edition="1", digest=completion["sha256"]
                )
                proof = operation + "-worker-closed"
                access.attest_completion(key, gen, outcome, proof)
                store.complete(access, operation, key, gen, outcome, proof)
                require(
                    store.settlement(access, operation, key, gen, outcome, proof)[
                        "state"
                    ]
                    == "DONE",
                    "partner_unsettled",
                    "Affiliation remains unsettled.",
                )
        resources = self._resources(profile, scope, operation, shutdown)
        proof = self._seal(
            broker,
            operation + ".worker.json",
            dict(
                thread=thread,
                session=session,
                archived=True,
                loaded=False,
                active_writer=False,
                work_root_uid=st.st_uid,
                work_root_mode=stat.S_IMODE(st.st_mode),
                assignment=a and a["assignment"],
            ),
        )
        evidence = self._seal(
            broker,
            operation + ".retirement.json",
            dict(
                schema="wb.managed-retirement.v1",
                profile_id=b["profile_id"],
                activation=activation,
                operation=operation,
                thread=thread,
                session=session,
                endpoint=b["endpoint"],
                resource_scope=resources["scope"],
                outstanding_jobs=resources["outstanding_jobs"],
                outstanding_assignments=resources["outstanding_assignments"],
                dirty_documents=resources["dirty_documents"],
                worker_disposition="stopped",
                writers_revoked=True,
                completion=completion,
                readbacks=[proof, *resources["readbacks"]],
            ),
        )
        return evidence
