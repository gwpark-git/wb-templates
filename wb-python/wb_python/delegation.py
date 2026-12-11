"""Optional bridge to the existing installed ad_native source-free bootstrap.

This bridge does not implement a scheduler, process manager or new Profile gate.
Calling create performs real authorized native work; merely configuring it does
not. Source pins/configuration are local operator inputs, never request fields.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import uuid

from .contracts import native_id, profile_name, text
from .errors import WorkbenchError, require
from ._files import no_links
from .profiles import pinned_module


class ExistingBootstrap:
    def __init__(self, installed_package, existing_config, source_pins, output_root):
        self.package = no_links(installed_package)
        self.config = copy.deepcopy(existing_config)
        self.pins = dict(source_pins)
        self.output_root = no_links(output_root)
        require(self.output_root.is_dir(), "bootstrap_unavailable", "Choose an existing private bootstrap output root.")
        require({"ad_common.py", "ad_native.py", "ad_resources.py"} <= set(self.pins),
                "helper_unpinned", "Pin the installed bootstrap and its peer modules.")
        self.last_invocation = None

    def create(self, profiles, parent_thread, profile, agent_profile, task):
        native_id(parent_thread)
        profile_name(profile)
        text(task)
        require(type(agent_profile) is str and agent_profile.startswith("P-"),
                "invalid_agent_profile", "Select an existing Agent Profile explicitly.")
        binding = profiles.binding(parent_thread)
        require(type(binding) is dict and binding.get("profile") == profile
                and bool(binding.get("confirmation")), "profile_unconfirmed",
                "The actual parent must have the selected genuine Profile confirmation.")
        recovery = profiles.recovery(profile, parent_thread)
        require((recovery.get("relation") or {}).get("kind") != "branch", "branch_unavailable",
                "A Branch requires a separately admitted destination before native bootstrap.")
        require(self.config.get("workspace") == str(profiles.workspace),
                "workspace_mismatch", "Existing bootstrap configuration belongs to another workspace.")
        config = copy.deepcopy(self.config)
        config["roles"] = {"worker": agent_profile}
        config["profile_selection"] = {"parent_thread": parent_thread, "profile": profile,
                                       "confirmation": binding["confirmation"],
                                       "confirmed_at_utc": binding.get("confirmed_at_utc")}
        scripts = self.package / "scripts"
        # Fixed approved peer names only; do not resolve code from request text.
        for filename in ("ad_common.py", "ad_native.py", "ad_resources.py"):
            from ._files import read_regular
            import hashlib
            raw = read_regular(scripts / filename, 262_144)
            require(hashlib.sha256(raw).hexdigest() == self.pins[filename],
                    "helper_changed", "Installed bootstrap source differs from its operator pins.")
        previous = {name: sys.modules.get(name) for name in ("ad_common", "ad_resources")}
        for name, module in previous.items():
            require(module is None or Path(getattr(module, "__file__", "")) == scripts / (name + ".py"),
                    "helper_conflict", "A different bootstrap peer is already imported.")
        actor = None
        directory = self.output_root / ("bootstrap-" + str(uuid.uuid4()))
        try:
            for name in ("ad_common", "ad_resources"):
                sys.modules[name] = pinned_module(scripts / (name + ".py"), self.pins[name + ".py"], name)
            native = pinned_module(scripts / "ad_native.py", self.pins["ad_native.py"], "_wb_python_existing_ad_native")
            actor = native.allocate(config, "worker", parent_thread, task)
            self.last_invocation = dict(actor)
            # Installed bootstrap sends only gate/policies/immutable persona snapshot.
            # It waits for that native process to exit before forwarding the real
            # recorded parent selection, then performs helper bind/startup.
            startup = native.bootstrap(config, actor, directory)
            require(startup.get("state") == "READY" and actor.get("bound") is True
                    and actor.get("thread_id") != parent_thread,
                    "bootstrap_failed", "Existing source-free bootstrap did not establish the child binding.")
            self.last_invocation = dict(actor)
            return dict(actor)
        except Exception:
            if actor is not None:
                self.last_invocation = dict(actor)
                # Existing Native.phase owns process cleanup on exception. Keep the
                # real invocation visible; do not fabricate DONE or terminate by PID.
            raise WorkbenchError("bootstrap_failed", "Existing bootstrap failed; inspect its owned receipt and retained AgentProfile invocation before retrying.") from None
        finally:
            for name, module in previous.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
