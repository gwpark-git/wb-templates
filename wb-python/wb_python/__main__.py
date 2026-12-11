"""Closed ordinary CLI; no bare wb command, listener or automatic worker launch."""
import argparse
import json
from pathlib import Path
import sys

from . import ProfileAccess, ReceiptLog, Workbench, WorkbenchError, build_request
from .errors import require


def main(argv=None):
    parser = argparse.ArgumentParser(description="Optional Python access to existing wb authorities")
    parser.add_argument("--workspace")
    parser.add_argument("--helper")
    parser.add_argument("--helper-sha256")
    parser.add_argument("--socket")
    parser.add_argument("--profile")
    parser.add_argument("--thread")
    parser.add_argument("--caller-thread")
    parser.add_argument("--receipts")
    parser.add_argument("--enable", action="append", default=["read"], choices=["read", "resume", "submit", "start"])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="Validate explicit JSON from stdin; read no workspace")
    sub.add_parser("profiles")
    sub.add_parser("recovery")
    sub.add_parser("main-target", help="Resolve the selected Profile's current Main")
    attach = sub.add_parser("attach")
    attach.add_argument("--resume", action="store_true")
    submit = sub.add_parser("submit")
    submit.add_argument("--message", required=True)
    submit.add_argument("--context", action="append", default=[])
    submit.add_argument("--start", action="store_true")
    for name in ("status", "events", "result", "start"):
        part = sub.add_parser(name)
        part.add_argument("--receipt", required=True, help="Native reference content hash in the selected receipt directory")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            raw = sys.stdin.buffer.read(65_537)
            require(len(raw) <= 65_536, "request_too_large", "Request input exceeds its byte bound.")
            value = build_request(json.loads(raw)).as_dict()
        else:
            require(all((args.workspace, args.helper, args.helper_sha256)), "invalid_configuration",
                    "Explicit workspace, installed helper and SHA256 pin are required.")
            profiles = ProfileAccess(args.workspace, args.helper, args.helper_sha256)
            if args.command == "profiles":
                value = {"profiles": profiles.list()}
            elif args.command == "main-target":
                value = profiles.main_target(args.profile)
            elif args.command == "recovery":
                value = profiles.recovery(args.profile, args.thread)
            else:
                require(all((args.socket, args.profile, args.thread)), "invalid_configuration",
                        "Explicit existing socket, Profile and native Thread are required.")
                receipts = ReceiptLog(args.receipts) if args.receipts else None
                with Workbench(profiles, args.socket, allowed_threads=(args.thread,),
                               caller_thread=args.caller_thread, enabled_operations=args.enable,
                               receipt_log=receipts) as wb:
                    if args.command in ("attach", "submit"):
                        session = wb.attach(args.profile, args.thread, resume=getattr(args, "resume", False))
                        if args.command == "attach":
                            value = session.as_dict()
                        else:
                            ref = wb.submit(session, {"message": args.message, "context": args.context})
                            queue_receipt = receipts.record(ref)
                            if args.start:
                                ref = wb.start(ref)
                            value = {"reference": ref.as_dict(), "receipt": receipts.record(ref),
                                     "queue_receipt": queue_receipt}
                    else:
                        require(receipts is not None, "invalid_configuration", "Select the owned receipt directory.")
                        ref = receipts.read(args.receipt)
                        require(ref.session.profile == args.profile and ref.session.thread_id == args.thread,
                                "reference_mismatch", "Receipt differs from the explicitly selected Profile/Thread.")
                        value = getattr(wb, args.command)(ref)
                        if args.command == "start":
                            value = {"reference": value.as_dict(), "receipt": receipts.record(value)}
        print(json.dumps(value, ensure_ascii=False, allow_nan=False))
        return 0
    except WorkbenchError as error:
        print(json.dumps({"error": error.as_dict()}, ensure_ascii=False))
        return 3
    except (ValueError, UnicodeError, TypeError):
        print(json.dumps({"error": {"code": "invalid_json", "message": "Explicit request must contain supported UTF8 JSON.", "acceptance_unknown": False}}))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
