"""Explicit adapter to the installed authoritative Session Protocols helper."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import os
from pathlib import Path
import re

from .contracts import native_id, profile_name
from .errors import WorkbenchError, require
from ._files import no_links, read_regular


def pinned_module(path, expected_sha256, name):
    path = no_links(path)
    require(path.is_absolute() and path.is_file() and not path.is_symlink(),
            "helper_unavailable", "A named installed helper is required.")
    require(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
            "helper_unpinned", "Pin the selected installed helper's SHA256.")
    raw = read_regular(path, 262_144)
    require(len(raw) <= 262_144 and hashlib.sha256(raw).hexdigest() == expected_sha256,
            "helper_changed", "The selected installed helper differs from its operator pin.")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "helper_unavailable", "Cannot load the installed helper.")
    module = importlib.util.module_from_spec(spec)
    # Compile only the already pinned installed source. This avoids writing a
    # __pycache__ into an installed helper directory during read-only access.
    exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    return module


class ProfileAccess:
    """No body crawl, synthetic confirmation or alternate Profile registry.

    Helper path/hash and workspace are trusted local operator configuration,
    never request-controlled fields. Importing wb_python reads none of them.
    """
    def __init__(self, workspace, helper_path, helper_sha256):
        self.workspace = Path(workspace).absolute()
        self._helper = pinned_module(helper_path, helper_sha256, "_wb_python_session_helper")
        self._root, self._config = self._invoke(self._helper.configuration, self.workspace)
        require(self._root == self.workspace, "workspace_mismatch",
                "Use the configured workspace root explicitly.")

    @staticmethod
    def _invoke(operation, *args):
        try:
            return operation(*args)
        except (ValueError, KeyError, TypeError, OSError, UnicodeError):
            raise WorkbenchError("profile_authority_error", "Authoritative Profile lookup or recovery failed.") from None

    def list(self):
        # Without a destination Thread, return only generally visible metadata.
        visible = getattr(self._helper, "visible_profiles", self._helper.profiles)
        return self._invoke(visible, self._root, self._config)

    def list_for(self, principal, threads):
        visible = getattr(self._helper, "visible_profiles", None)
        if visible is None:
            return self.list()
        known = self.list()
        for thread_id, profile in threads:
            scope = self._invoke(visible, self._root, self._config, native_id(thread_id), principal)
            if profile in scope:
                known[profile] = scope[profile]
        return known

    def binding(self, thread_id):
        native_id(thread_id)
        return self._invoke(self._helper.bound, self._root, self._config, thread_id)

    def main_target(self, profile):
        """Resolve the selected Profile's authoritative ordinary or command Main."""
        profile_name(profile)
        resolve = getattr(self._helper, "main_target", None)
        require(callable(resolve), "helper_capability_unavailable",
                "The installed Session Protocols helper lacks Main resolution.")
        return self._invoke(resolve, self._root, self._config, profile)

    @contextmanager
    def legacy_guard(self, profile, thread=None, *, bootstrap=False):
        """Hold the authoritative writer lock through a legacy native effect."""
        guard = getattr(self._helper, "managed_legacy_guard", None)
        if guard is not None:
            try:
                supports_bootstrap = callable(getattr(self._helper, "main_target", None))
                options = {"bootstrap": True} if bootstrap and supports_bootstrap else {}
                with guard(self._root, self._config, profile, thread, **options) as owner:
                    yield owner
            except WorkbenchError:
                raise
            except (ValueError, KeyError, OSError):
                raise WorkbenchError("managed_route_required", "This target requires its current managed route.") from None
            return
        # Earlier pinned helpers already provide the binding-store lock. Read the
        # durable enrollment under that same lock even after policy withdrawal.
        with self._helper.locked(self._root, self._config):
            binding_path = self._helper.local(self._root, self._config['bindings'], self._config)
            marker = any(binding_path.with_suffix(binding_path.suffix + ext).exists() for ext in ('.managed-head','.managed-pending'))
            require(not marker, 'managed_route_required', 'The pinned helper cannot validate managed enrollment revisions.')
            data = self._invoke(self._helper.bindings, self._root, self._config)
            rows = data.get("managed_sessions_v1", {})
            require(not any(k.startswith("managed_sessions") and k != "managed_sessions_v1" for k in data)
                    and type(rows) is dict and profile not in rows
                    and not any(thread in row.get("threads", {}) for row in rows.values()),
                    "managed_route_required", "This target requires its current managed route.")
            yield

    @contextmanager
    def legacy_bootstrap_guard(self, profile, thread):
        # The bootstrap subprocess binds via the ordinary lifecycle lock. A
        # separate shared lock spans source-free allocation, bind and startup.
        owner = self._helper.local(self._root, self._config['bindings'], self._config)
        path = no_links(owner.with_suffix(owner.suffix + '.legacy-bootstrap.lock'))
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            with self.legacy_guard(profile, thread, bootstrap=True):
                pass
            yield
        finally:
            os.close(fd)

    def recovery(self, profile, thread_id):
        profile_name(profile)
        native_id(thread_id)
        binding = self.binding(thread_id)
        require(binding is not None and binding.get("profile") == profile,
                "profile_unconfirmed", "Select the Thread's existing confirmed Profile before recovery.")
        return self._invoke(self._helper.startup, self._root, self._config, thread_id)

    def recover_profile(self, profile, confirmation):
        """Read the explicitly selected Profile without a native Thread."""
        profile_name(profile)
        recover = getattr(self._helper, "selected_recovery", None)
        require(callable(recover), "helper_capability_unavailable",
                "The selected helper edition does not support recovery by Profile name.")
        return self._invoke(recover, self._root, self._config, profile, confirmation)

    def verify_branch_route(self, reference, principal, native_socket):
        """Check the real local contents process, native destination and operator grant."""
        check = getattr(self._helper, "derived_admission", None)
        require(callable(check), "branch_unavailable", "Selected Profile helper cannot attest a branch route.")
        result = self._invoke(check, self._root, self._config, reference.thread_id, principal,
                              reference.profile, os.getpid(), native_socket, reference.session_id)
        require(result.get("state") == "ADMITTED" and result.get("thread") == reference.thread_id
                and result.get("profile") == reference.profile, "branch_unavailable",
                "Branch admission does not match the current local research route.")

    def runtime_binding(self, session_id):
        """Inspect the exact independent Session in the existing bindings owner."""
        validate = getattr(self._helper, "runtime_session_id", None)
        independent = getattr(self._helper, "runtime_sessions", None)
        require(callable(validate) and callable(independent), "helper_capability_unavailable",
                "The selected helper edition does not support independent Session bindings.")
        self._invoke(validate, session_id)
        data = self._invoke(self._helper.bindings, self._root, self._config)
        return self._invoke(independent, data).get(session_id)
