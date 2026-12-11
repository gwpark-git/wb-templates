"""Advanced read-only SDK recovery from an existing receipt and operator inputs.

No submission/resume/start/bootstrap is enabled. All actual values come from the
existing operator/receipt owner, not a policy builder in this script.
"""
import argparse
import json

from wb_python import ProfileAccess, ReceiptLog, Workbench, WorkbenchError


def main():
    parser = argparse.ArgumentParser(description="Read one retained native receipt through the existing SDK")
    for name in ("workspace", "helper", "helper-sha256", "socket", "profile", "thread", "caller-thread", "receipts", "receipt"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        profiles = ProfileAccess(args.workspace, args.helper, args.helper_sha256)
        log = ReceiptLog(args.receipts)
        reference = log.read(args.receipt)
        with Workbench(profiles, args.socket, allowed_threads=(args.thread,),
                       caller_thread=args.caller_thread, enabled_operations=("read",), receipt_log=log) as wb:
            selected = wb.attach(args.profile, args.thread)
            snapshot = wb.status(reference)
            output = {"selected_session": selected.as_dict(), "status": snapshot,
                      "events": wb.events(reference), "native_work_submitted": False}
            if snapshot["state"] in {"completed", "failed", "interrupted"}:
                output["result"] = wb.result(reference)
            else:
                output["next_action"] = "Keep the same receipt and read later; no resume or resend occurred."
            print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except WorkbenchError as error:
        print(json.dumps({"error": error.as_dict(), "native_work_submitted": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
