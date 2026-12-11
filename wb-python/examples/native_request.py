"""Explicit authorized native example; not executed by installation or tests.

Supply only an already authorized other Thread. This sends actual model context
when --submit is selected. No environment or project files are collected.
"""
import argparse
import json
from wb_python import ProfileAccess, ReceiptLog, Workbench, WorkbenchError

p = argparse.ArgumentParser()
for name in ("workspace", "helper", "helper-sha256", "socket", "profile", "thread", "caller-thread", "receipts"):
    p.add_argument("--" + name, required=True)
p.add_argument("--resume", action="store_true")
p.add_argument("--submit", action="store_true")
p.add_argument("--wait-seconds", type=float, default=30)
p.add_argument("--message", default="Return one short inert text response about a synthetic scalar.")
args = p.parse_args()
profiles = ProfileAccess(args.workspace, args.helper, args.helper_sha256)
operations = ["read"] + (["resume"] if args.resume else []) + (["submit", "start"] if args.submit else [])
with Workbench(profiles, args.socket, allowed_threads=[args.thread], caller_thread=args.caller_thread,
               enabled_operations=operations, receipt_log=ReceiptLog(args.receipts)) as wb:
    session = wb.attach(args.profile, args.thread, resume=args.resume)
    print(json.dumps({"selected_session": session.as_dict()}))
    if args.submit:
        ref = wb.submit(session, {"message": args.message})
        print(json.dumps({"native_reference": ref.as_dict(), "receipt": wb.receipts.record(ref)}))
        # Native queue/add can auto-start; keep the acknowledged IDs and poll
        # snapshots. No immediate start/retry is needed for a visibility gap.
        try:
            print(json.dumps({"result": wb.wait(ref, timeout=args.wait_seconds)}))
        except WorkbenchError as error:
            print(json.dumps({"error": error.as_dict(), "receipt": wb.receipts.record(ref)}))
        # The process may also exit after acknowledgement and reconnect with its
        # retained receipt. An unloaded Thread needs explicit same-ID --resume
        # before a followup submission; history/result reads do not auto-resume.
