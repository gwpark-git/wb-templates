"""Finite standalone operator entry using the same managed authority as a Notebook."""

import argparse
import json
import sys

from .contracts import fields
from .errors import WorkbenchError, require
from .managed import ManagedStudies

# Closed operator commands. Main result reconciliation takes the original
# destination and is available only through this private operator route.
OPERATIONS = {
    "enroll": (
        (
            "profile",
            "operation",
            "confirmation",
            "expected_binding_sha256",
            "expected_handoff_sha256",
        ),
        (),
    ),
    "recover_main": (
        (
            "profile",
            "activation",
            "operation",
            "confirmation",
            "expected_handoff_sha256",
        ),
        (),
    ),
    "profiles": ((), ()),
    "overview": ((), ()),
    "capabilities": (("profile",), ()),
    "affiliations": (("profile", "activation"), ()),
    "register_affiliated": (("profile", "activation", "operation", "foundation", "foundation_version",
                             "topic", "description", "decision"), ()),
    "set_membership": (("profile", "activation", "operation", "individual", "active", "expected", "decision"), ()),
    "set_affiliation_preferences": (("profile", "activation", "operation", "expected", "default", "labels", "decision"), ()),
    "partners": (("profile",), ()),
    "status": (("profile",), ()),
    "lookup": (("profile", "operation"), ()),
    "open": (("profile", "activation", "operation", "task"), ("partner", "settings")),
    "attach": (("profile", "activation", "thread", "session"), ()),
    "records": (("profile", "activation", "thread", "session"), ("limit",)),
    "observe": (("profile", "activation", "thread", "session"), ()),
    "submit": (
        ("profile", "activation", "thread", "session", "operation", "request"),
        (),
    ),
    "result": (("profile", "activation", "thread", "session", "operation"), ()),
    "inspect_return": (("profile", "activation", "thread", "session", "retirement"), ()),
    "main_result": (("profile", "activation", "thread", "session", "operation"), ()),
    "retire": (
        ("profile", "activation", "thread", "session", "operation", "summary"),
        ("shutdown",),
    ),
}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Use a private local managed study policy. Read a JSON argument object from stdin."
    )
    parser.add_argument("--policy", required=True)
    parser.add_argument("action", choices=OPERATIONS)
    opts = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(65537)
        require(
            len(raw) <= 65536,
            "request_too_large",
            "Managed input exceeds its byte limit.",
        )
        data = json.loads(raw or b"{}")
        fields(data, *OPERATIONS[opts.action])
        with ManagedStudies.from_policy(opts.policy) as study:
            if opts.action == "main_result":
                from ._main_session import MainSession

                original = (data["activation"], data["thread"], data["session"])
                result = MainSession(study, data["profile"], _original=original).result(
                    data["operation"]
                )
            else:
                result = getattr(study, opts.action)(**data)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except WorkbenchError as error:
        print(json.dumps({"error": error.as_dict()}))
        return 3
    except (OSError, ValueError, TypeError, KeyError):
        print(
            json.dumps(
                {
                    "error": {
                        "code": "managed_unavailable",
                        "message": "The selected operation is unavailable.",
                    }
                }
            )
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
