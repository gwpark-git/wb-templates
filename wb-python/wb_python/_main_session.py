"""Operator-side adapter for an already enrolled native Main on one activation."""

from contextlib import ExitStack, contextmanager
import hashlib
import json

from ._files import no_links, read_regular
from .capacity import ExpandedRequest
from .contracts import build_request, encoded, native_id, profile_name
from .errors import WorkbenchError, require
from .workbench import thread_state


class MainSession:
    """Keep the original destination through a TUI connection and its reconciliation."""

    def __init__(self, studies, profile, *, _original=None):
        self.studies = studies
        self.profile = profile_name(profile)
        studies._check_policy(profile)
        route = studies._route
        target = route.get("main_targets", {}).get(profile)
        require(
            target and route.get("origin", "operator") in ("operator", "main"),
            "managed_main_required",
            "Select an enrolled operator Main route.",
        )
        state = studies._owner("status", profile)
        if _original is None:
            require(
                state.get("phase") == "OPEN" and state.get("valid_main"),
                "managed_main_closed",
                "Main entry requires its current OPEN activation.",
            )
            activation, thread, session = (
                state["activation"],
                target["thread"],
                target["session"],
            )
        else:
            activation, thread, session = _original
            require(
                (thread, session) == (target["thread"], target["session"]),
                "managed_main_required",
                "The original Main has no matching operator route.",
            )
        self.scope = studies._scope(activation, thread, session)
        self.thread, self.session, self.cwd = thread, session, target["cwd"]
        self._profile_id = state.get("profile_id")
        self._parent_input = state.get("parent_intake_available") is True
        require(
            any(
                row.get("role") == "Main"
                and row.get("principal") == studies.principal
                and all(row.get(k) == v for k, v in self.scope.items())
                for row in state.get("activities", ())
            ),
            "managed_main_required",
            "The configured identity is not this operator's Main.",
        )
        if _original is None:
            with self._guard("connect"):
                pass

    @contextmanager
    def _guard(self, right):
        try:
            with self.studies._owner(
                "bound_guard", self.profile, self.scope, right
            ) as binding:
                require(
                    binding.get("role") == "Main"
                    and binding.get("profile_id") == self._profile_id,
                    "managed_main_required",
                    "The selected Main binding changed.",
                )
                self._check_peer_route()
                yield binding
        except WorkbenchError:
            raise
        except (OSError, ValueError, TypeError, KeyError):
            raise WorkbenchError(
                "managed_unavailable", "The current Main grant is unavailable."
            ) from None

    def _check_peer_route(self):
        self.studies._owner(
            "route_uid",
            self.profile,
            self.scope["endpoint"],
            self.studies._route["worker_uid"],
        )

    @contextmanager
    def view_guard(self):
        """Hold the owner release fence while forwarding selected native content."""
        with self._guard("submit") as binding:
            if self.studies._native is not None:
                self.studies._native._check_config()
            yield binding

    def authorize_view(self):
        with self.view_guard():
            pass

    def _available(self):
        native = self.studies._worker()
        require(
            not native.archived(self.thread, self.session, self.cwd),
            "managed_main_archived",
            "The enrolled native Main is archived.",
        )
        return native

    def entry(self):
        attached = self.studies._action(self.profile, "attach", **self.scope)
        with self._guard("connect"):
            recovery = attached.get("recovery", {})
            require(
                attached.get("role") == "Main"
                and recovery.get("state") == "READY"
                and recovery.get("profile") == self.profile
                and recovery.get("handoff_sha256"),
                "managed_main_required",
                "Verified Main recovery is unavailable.",
            )
            self.studies._worker().verify_main_entry(
                self.thread, self.session, self.cwd
            )
            return dict(
                profile=self.profile,
                activation=self.scope["activation"],
                thread=self.thread,
                session=self.session,
                recovery=recovery,
            )

    def resume(self):
        with self.view_guard():
            return self.studies._worker().resume_main(
                self.thread, self.session, self.cwd
            )

    def metadata(self):
        """Read the selected Main without hydrating its persisted conversation."""
        with self.view_guard():
            native = self.studies._worker()
            current = native.verify_main_entry(self.thread, self.session, self.cwd)
            if thread_state(current)[0] == "notLoaded":
                return dict(current, turns=[], preview="")
            return current

    def loaded(self):
        with self.view_guard():
            native = self.studies._worker()
            current = native.verify_main_entry(self.thread, self.session, self.cwd)
            return thread_state(current)[0] != "notLoaded" and native.loaded(
                self.thread
            )

    def page(self, method, clean):
        """Read one native cursor page while the selected Main remains admitted."""
        allowed = {
            "thread/turns/list": {
                "threadId",
                "limit",
                "cursor",
                "sortDirection",
                "itemsView",
            },
            "thread/items/list": {
                "threadId",
                "turnId",
                "limit",
                "cursor",
                "sortDirection",
            },
        }
        require(
            method in allowed
            and type(clean) is dict
            and clean.keys() <= allowed[method]
            and clean.get("threadId") == self.thread,
            "managed_destination_changed",
            "Expected a history page from this Main.",
        )
        with self.view_guard():
            native = self._available()
            require(
                native.verify(self.thread, self.session, self.cwd)
                in ("idle", "active"),
                "managed_main_unloaded",
                "Resume this Main before reading native history.",
            )
            return native._call(method, clean)

    def read(self, include_turns=False):
        require(
            type(include_turns) is bool,
            "invalid_contract",
            "Select a Boolean history option.",
        )
        with self.view_guard():
            selected = self._available().selected_thread(
                self.thread, self.session, self.cwd, include_turns=include_turns
            )
            require(
                thread_state(selected)[0] != "notLoaded",
                "managed_main_unloaded",
                "Explicitly resume the enrolled Main before reading native content.",
            )
            return selected

    def _evidence_root(self):
        profiles = self.studies._profiles
        cfg = profiles._config
        relative = f"{cfg['state_root']}/managed-main/{self.thread}"
        path = no_links(profiles._helper.local(profiles.workspace, relative, cfg))
        for directory in (path.parent, path):
            directory.mkdir(mode=0o700, exist_ok=True)
            profiles._helper.sync_directory(directory.parent)
        return path

    def submit(self, operation, message, *, _parking=None):
        operation = native_id(operation)
        request = build_request({"message": message})
        if _parking is None:
            with self.view_guard():
                self._available().verify(self.thread, self.session, self.cwd)
            if self._parent_input:
                for previous in self.studies._action(self.profile, "return-carriers", **self.scope):
                    if previous != operation:
                        self.result(previous)
        root = self._evidence_root()
        op = self.studies._action(
            self.profile,
            "submit",
            **self.scope,
            operation=operation,
            payload_sha256=request.sha256,
            **({"parking_intake": _parking[0], "parking_retirement": _parking[1]} if _parking else {}),
        )
        if op["state"] != "PREPARED":
            return self.studies._receipt(op)

        def dispatch(batch=()):
            # The owner holds its effect lock here. Preserve definite non-dispatch
            # separately from loss of the acknowledgement of an attempted turn.
            try:
                self._check_peer_route()
                native = self._available()
            except (OSError, ValueError):
                self._declined(root, operation, "pre_dispatch")
                raise
            try:
                composed = request
                if batch:
                    composed = ExpandedRequest(request.message, tuple(batch))
                    self.studies._seal(root, operation + ".input.json", {
                        "operation": operation, "request_sha256": request.sha256,
                        "native_input_sha256": hashlib.sha256(encoded(composed.native_input())).hexdigest(),
                        "returns": [hashlib.sha256(packet.encode()).hexdigest() for packet in batch],
                    })
                return native.begin_turn(
                    self.thread, self.session, self.cwd, operation, composed
                )
            except WorkbenchError as error:
                if error.code == "native_rejected" or getattr(
                    error, "before_native_turn", False
                ):
                    self._declined(root, operation, error.code)
                raise

        if self._parent_input:
            sent = self.studies._dispatch(self.profile, operation, dispatch, parent_input=True)
        else:
            sent = self.studies._dispatch(self.profile, operation, dispatch)
        if (
            sent["state"] == "EXECUTING"
            and (root / (operation + ".declined.json")).exists()
        ):
            return self.result(operation)
        return self.studies._receipt(sent)

    def _declined(self, root, operation, reason):
        self.studies._seal(
            root,
            operation + ".declined.json",
            dict(
                **self.scope,
                operation=operation,
                reason=reason,
            ),
        )

    def _decline_evidence(self, root, operation):
        name = operation + ".declined.json"
        if not (root / name).exists():
            return None
        raw = read_regular(root / name)
        declined = json.loads(raw)
        require(
            declined.get("operation") == operation
            and all(declined.get(k) == v for k, v in self.scope.items())
            and isinstance(declined.get("reason"), str),
            "managed_receipt_changed",
            "Original non-dispatch evidence differs.",
        )
        ref = dict(
            path=str((root / name).relative_to(self.studies._profiles.workspace)),
            sha256=hashlib.sha256(raw).hexdigest(),
        )
        return self.studies._seal(
            root,
            operation + ".settlement.json",
            dict(
                schema="wb.managed-effect-settlement.v1",
                profile_id=self._profile_id,
                activation=self.scope["activation"],
                endpoint=self.scope["endpoint"],
                operation=operation,
                disposition="not-accepted",
                readbacks=[ref],
            ),
        )

    def _check_operation(self, op):
        require(
            op.get("kind") == "submit"
            and all(op.get(k) == v for k, v in self.scope.items()),
            "request_not_authorized",
            "Operation belongs to a different Main destination.",
        )

    def result(self, operation):
        """Settle an existing operation once, then authorize disclosure independently."""
        studies, profile = self.studies, self.profile
        operation = native_id(operation)
        evidence = None
        with ExitStack() as held:
            try:
                original = held.enter_context(
                    studies._owner("settlement_guard", profile, operation)
                )
            except (OSError, KeyError, TypeError, ValueError):
                # Prepared operations have no native dispatch to reconcile. The
                # owner also handles its separately designated Parking control.
                op = studies._action(profile, "lookup", operation=operation)
                self._check_operation(op)
                require(
                    op["state"] not in ("EXECUTING", "ACCEPTED", "SETTLED"),
                    "managed_unavailable",
                    "Original settlement authority is unavailable.",
                )
                return dict(studies._receipt(op), messages=[])

            self._check_operation(original)
            require(
                original.get("profile_id") == self._profile_id,
                "request_not_authorized",
                "Original Main Profile changed.",
            )
            if original["state"] in ("EXECUTING", "ACCEPTED"):
                self._check_peer_route()
                root = self._evidence_root()
                evidence = self._decline_evidence(root, operation)
                if evidence is None:
                    # A lost acknowledgement closes the failed exchange. This
                    # read of the original operation may open a fresh pinned
                    # link to the worker. It never submits the turn again.
                    if studies._native is not None and studies._native.closed:
                        studies.close()
                    evidence = studies._freeze_result(
                        original,
                        self.scope,
                        {"profile_id": self._profile_id, "profile": profile},
                        root,
                        self.cwd,
                        operation,
                    )

        if evidence is not None:
            if "path" not in evidence:
                # The original lookup grant controls nonterminal receipt metadata.
                studies._action(profile, "lookup", operation=operation)
                return evidence
            studies._action(profile, "settle", operation=operation, evidence=evidence)

        op = studies._action(profile, "lookup", operation=operation)
        receipt = studies._receipt(op)
        if receipt["state"] != "SETTLED":
            return dict(receipt, messages=[])
        try:
            with self.view_guard():
                evidence = studies._read_pin(op["evidence"])
                return studies._read_pin(evidence["readbacks"][0])
        except WorkbenchError as error:
            if error.code not in ("managed_unavailable", "managed_main_required"):
                raise
        # The exact request already settled. Parking or withdrawal of the live
        # payload grant may leave only its original operation receipt available.
        receipt = studies._receipt(
            studies._action(profile, "lookup", operation=operation)
        )
        return dict(receipt, messages=[], payload_released=False)
