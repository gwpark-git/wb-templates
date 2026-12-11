"""Use the current Main's authenticated Affiliated Agent route."""
import argparse
import json
import os
import sys

from .contracts import native_id
from .errors import WorkbenchError
from .managed_broker import MAX_INPUT, ManagedPeer


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "partners", "open", "attach", "submit", "result", "lookup", "retire"))
    args = parser.parse_args(argv)
    try:
        peer = ManagedPeer(os.environ["WB_MAIN_SOCKET"], int(os.environ["WB_MAIN_BROKER_UID"]),
                           os.environ["WB_MAIN_PRINCIPAL"])
        binding = dict(activation=int(os.environ["WB_MAIN_ACTIVATION"]),
                       thread=native_id(os.environ["CODEX_THREAD_ID"]), session=native_id(os.environ["CODEX_SESSION_ID"]))
        data = {}
        if args.action not in ("status", "partners"):
            raw = sys.stdin.buffer.read(MAX_INPUT + 1)
            if len(raw) > MAX_INPUT:
                raise ValueError("Request exceeds limit")
            data = json.loads(raw)
        result = peer.request(args.action, data, main=binding)
    except WorkbenchError as error:
        print(json.dumps({"error": error.as_dict()}))
        return 3
    except (ValueError, KeyError, TypeError, OSError):
        print(json.dumps({"error": {"code": "main_route_unavailable",
                         "message": "Check the commissioned Main route and request. Reconcile a sent operation by its original ID."}}))
        return 3
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
