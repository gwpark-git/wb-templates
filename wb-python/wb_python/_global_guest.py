"""Private bridge from an admitted Sub to one genuine caller-owned Global invocation."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat

from ._files import no_links, read_regular
from .contracts import canonical_cwd, encoded, fields, opaque_id
from .errors import require
from .profiles import pinned_module

ACTIONS = {"discover", "assign", "use", "settle"}


def validate(settings, profiles):
    fields(settings, ("path", "sha256", "root", "profiles"))
    require(
        type(settings["sha256"]) is str
        and re.fullmatch("[a-f0-9]{64}", settings["sha256"]),
        "invalid_policy",
        "Expected the exact Global owner helper edition.",
    )
    for key in ("root", "path"):
        canonical_cwd(settings[key])
    require(
        isinstance(settings["profiles"], dict)
        and settings["profiles"].keys() <= set(profiles),
        "invalid_policy",
        "Global guest grant outside the local Profiles.",
    )
    for grants in settings["profiles"].values():
        require(
            isinstance(grants, dict) and len(grants) <= 32,
            "invalid_policy",
            "Too many enabled Global roles.",
        )
        for name, grant in grants.items():
            require(
                re.fullmatch(r"P-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?", name),
                "invalid_policy",
                "Invalid Global role.",
            )
            fields(grant, ("version", "sha256", "revision", "actions"))
            require(
                type(grant["version"]) is int
                and grant["version"] > 0
                and isinstance(grant["sha256"], str)
                and re.fullmatch("[a-f0-9]{64}", grant["sha256"])
                and type(grant["actions"]) is list
                and all(isinstance(a, str) and a in ACTIONS for a in grant["actions"]),
                "invalid_policy",
                "Invalid Global guest edition or actions.",
            )
            opaque_id(grant["revision"])


def _hash(data):
    return hashlib.sha256(encoded(data)).hexdigest()


class GlobalGuest:
    def __init__(self, studies, profile, binding):
        self.studies, self.profile, self.b = studies, profile, binding
        self.settings = studies._route["global_guests"]
        self.name = binding.get("requested_partner")
        self.db = None
        self.proof = None

    def __enter__(self):
        profiles = self.studies._profiles
        root = Path(self.settings["root"])
        if root.is_relative_to(profiles.workspace):
            profiles._helper.local(
                profiles.workspace,
                str(root.relative_to(profiles.workspace)),
                profiles._config,
            )
        excluded = [
            profiles.workspace / name
            for name in profiles._config.get("excluded_paths", [])
        ]
        root = no_links(root)
        info = root.stat()
        require(
            info.st_uid == os.geteuid()
            and stat.S_ISDIR(info.st_mode)
            and not info.st_mode & 0o077,
            "guest_owner_unavailable",
            "Use a private operator-owned Global store.",
        )
        api = pinned_module(
            self.settings["path"], self.settings["sha256"], "_wb_global_guest_owner"
        )
        require(
            callable(getattr(api.Store, "invoke_bound", None))
            and callable(getattr(api.Store, "settle_bound", None))
            and callable(getattr(api.Store, "instance_bound", None)),
            "guest_owner_unsupported",
            "Managed Global guests require Agent Profiles 0.5.0 keyed invocation and settlement.",
        )
        self.db = api.Store(root, excluded=excluded)
        return self, self

    def __exit__(self, *_):
        self.db.close()

    def _grant(self, action, name):
        self.studies._check_policy(self.profile)
        grant = self.settings["profiles"].get(self.profile, {}).get(name)
        require(
            grant is not None and action in grant["actions"],
            "guest_unavailable",
            "No current Global guest grant for this operation.",
        )
        return grant

    def _foundation(self, name, grant):
        document = json.loads(self.db.master(name)["document"])
        require(
            document["name"] == name
            and document["version"] == grant["version"]
            and _hash(document) == grant["sha256"],
            "guest_unavailable",
            "The Global foundation differs from the admitted edition.",
        )
        return document

    def roster(self, access):
        rows = []
        for name in self.settings["profiles"].get(self.profile, {}):
            try:
                grant = self._grant("discover", name)
                self._grant("assign", name)
                self._grant("use", name)
                self._foundation(name, grant)
            except (ValueError, OSError):
                continue
            rows.append(
                dict(
                    kind="global", guest=name, foundation=name, version=grant["version"]
                )
            )
        return rows

    def _subject(self, revision):
        return _hash(
            [
                self.studies._route["workspace"],
                self.studies.principal,
                self.profile,
                self.b["activation"],
                self.b["thread"],
                self.b["session"],
                self.b["endpoint"],
                self.b["operation"],
                self.name,
                self.settings["root"],
                revision,
            ]
        )

    def _record(self):
        root, _ = self.studies._location(self.b)
        return root, json.loads(read_regular(root / "partner.json", 8192))

    def _packet(self, document):
        base = {
            "task": self.b["task"],
            "foundation": {
                k: document[k] for k in ("name", "version", "persona", "authority")
            },
            "kind": "global",
        }
        require(
            len(encoded(base)) <= 12000,
            "guest_foundation_too_large",
            "The complete admitted Global persona exceeds the delivery budget.",
        )
        return {**base, "bytes": len(encoded(base)), "digest": _hash(base)}

    def assign(self, access, operation, name, task):
        require(
            self.name == name
            and self.b["operation"] == operation
            and task == self.b["task"],
            "guest_unavailable",
            "Different Global reservation.",
        )
        grant = self._grant("assign", name)
        self._grant("use", name)
        self._packet(self._foundation(name, grant))
        row = self.db.invoke_bound(
            name,
            self.b["session"],
            task,
            self.b["thread"],
            operation=operation,
            subject_sha256=self._subject(grant["revision"]),
            snapshot_sha256=grant["sha256"],
        )
        require(
            row["state"] == "ACTIVE" and row["generation"] == 1,
            "guest_unavailable",
            "Original Global instance has advanced.",
        )
        return dict(
            kind="global",
            guest=name,
            version=grant["version"],
            grant_revision=grant["revision"],
            snapshot_sha256=grant["sha256"],
            assignment=f"{name}/{row['id']:06d}",
            instance=row["id"],
            generation=row["generation"],
        )

    def _instance(self, handle, generation, action, *, include_done=False):
        root, link = self._record()
        grant = self._grant(action, self.name)
        require(
            link.get("kind") == "global"
            and link["guest"] == self.name
            and link["assignment"] == handle
            and link["generation"] == generation,
            "guest_unavailable",
            "Different bound Global invocation.",
        )
        row = self.db.instance_bound(
            self.name,
            link["instance"],
            self.b["session"],
            subject_sha256=self._subject(link["grant_revision"]),
        )
        require(
            row["runtime_agent"] == self.b["thread"]
            and row["generation"] == generation
            and row["task"] == self.b["task"]
            and link["assignment"] == f"{self.name}/{row['id']:06d}"
            and _hash(json.loads(row["snapshot"])) == link["snapshot_sha256"],
            "guest_unavailable",
            "Global instance, runtime or pinned snapshot has changed.",
        )
        if action != "settle":
            require(
                (row["state"] == "ACTIVE" or include_done and row["state"] == "DONE")
                and (link["snapshot_sha256"], link["grant_revision"])
                == (grant["sha256"], grant["revision"]),
                "guest_unavailable",
                "The previous Global guest grant is no longer active.",
            )
            self._foundation(self.name, grant)
        return root, link, row

    def context(self, access, handle, generation):
        _, _, row = self._instance(handle, generation, "use")
        return self._packet(json.loads(row["snapshot"]))

    def authorize_retired_result(self, access, handle, generation):
        root, _, row = self._instance(handle, generation, "use", include_done=True)
        require(row["state"] == "DONE", "guest_unavailable", "The previous guest assignment is not settled.")
        delivery = json.loads(read_regular(root / "guest-delivery.json", 8192))
        require(delivery["assignment"] == handle and delivery["generation"] == generation and delivery.get("runtime")
                and delivery["digest"] == self._packet(json.loads(row["snapshot"]))["digest"],
                "delivery_unverified", "The previous guest input cannot be verified.")

    def status(self, access, handle, generation):
        root, link, row = self._instance(handle, generation, "use", include_done=True)
        result = {
            k: link[k] for k in ("kind", "guest", "version", "assignment", "generation")
        }
        result["instance_state"] = row["state"]
        if (root / "guest-delivery.json").exists():
            saved = json.loads(read_regular(root / "guest-delivery.json", 8192))
            result.update(
                state="ACTIVE", runtime=saved["runtime"], turn=saved["runtime"]
            )
        else:
            result["state"] = (
                "SUBMITTING" if (root / "guest-intent.json").exists() else "PREPARED"
            )
        if row["state"] == "DONE":
            result["state"] = "DONE"
        return result

    def dispatch(self, access, operation, handle, generation, send):
        # Session Protocols already holds the exact binding/effect fence. The
        # Global transaction protects snapshot/state through this short handoff.
        with self.db.transaction():
            root, _, row = self._instance(handle, generation, "use")
            packet = self._packet(json.loads(row["snapshot"]))
            intent = {
                "operation": operation,
                "assignment": handle,
                "generation": generation,
                "digest": packet["digest"],
            }
            require(
                not (root / "guest-intent.json").exists(),
                "guest_pending",
                "Inspect the original Global guest operation.",
            )
            self.studies._seal(root, "guest-intent.json", intent)
            receipt = send(packet)
            require(
                receipt.get("digest") == packet["digest"],
                "delivery_unverified",
                "Native guest input digest differs.",
            )
            self.studies._seal(
                root, "guest-delivery.json", {**intent, "runtime": receipt["runtime"]}
            )

    def effect(self, access, handle, generation, send):
        with self.db.transaction():
            root, _, row = self._instance(handle, generation, "use")
            packet = self._packet(json.loads(row["snapshot"]))
            require(
                (root / "guest-delivery.json").is_file()
                and json.loads(read_regular(root / "guest-delivery.json", 8192))[
                    "digest"
                ]
                == packet["digest"],
                "guest_pending",
                "The original guest handoff must be verified before follow-up.",
            )
            return send(packet)

    def observe(self, access, operation, handle, generation, runtime, digest):
        root, _, row = self._instance(handle, generation, "use")
        original = json.loads(read_regular(root / "guest-intent.json", 8192))
        require(
            operation == original["operation"] + "-observe"
            and runtime
            and original["assignment"] == handle
            and original["generation"] == generation
            and original["digest"]
            == digest
            == self._packet(json.loads(row["snapshot"]))["digest"],
            "delivery_unverified",
            "Different managed guest input.",
        )
        self.studies._seal(
            root, "guest-delivery.json", {**original, "runtime": runtime}
        )

    def check_settlement(self, handle, generation):
        self._instance(handle, generation, "settle")

    def attest_completion(self, handle, generation, outcome, proof):
        self.proof = (handle, generation, outcome, proof)

    def complete(self, access, operation, handle, generation, outcome, proof):
        root, link, row = self._instance(handle, generation, "settle")
        require(
            self.proof == (handle, generation, outcome, proof),
            "guest_unavailable",
            "Explicit native closure evidence is required.",
        )
        intent = (root / "guest-intent.json").is_file()
        delivered = (root / "guest-delivery.json").is_file()
        require(
            not intent or delivered,
            "guest_pending",
            "A previous guest delivery requires reconciliation.",
        )
        state = (
            "Completed managed Global guest study."
            if delivered
            else "Managed Global guest retired before the first verified turn."
        )
        return self.db.settle_bound(
            self.name,
            link["instance"],
            self.b["session"],
            subject_sha256=self._subject(link["grant_revision"]),
            generation=generation,
            operation=operation,
            body=state,
            evidence=[outcome["ref"], outcome["digest"], proof],
        )

    def settlement(self, access, operation, handle, generation, outcome, proof):
        # Keyed replay rechecks the exact stored proof and current generation,
        # repairs an interrupted projection and cannot write a second note.
        return self.complete(access, operation, handle, generation, outcome, proof)
