"""Conditional genuine Sandbox Client workflow, using an existing reviewed policy.

Pair with Client 0.4.2 and wb-python 0.10.2. Inspect and read do not
dispatch work. Submit sends one actual Agentic AI request. No policy,
Session, backend, credentials or permissions are created by this example.
"""
import argparse
import json
import math

from wb_client import Client, ClientError
from wb_python import LocalTransport, WorkbenchError
from wb_python.endpoint import OperatorPolicy

TERMINAL = {"completed", "failed", "interrupted"}


def emit(stage, **fields):
    print(json.dumps({"stage": stage, **fields}, ensure_ascii=False), flush=True)


def inspect_request(request, args):
    snapshot = request.status()
    emit("status", snapshot=snapshot)
    emit("events", events=request.events())
    if snapshot["active_flags"]:
        emit("intervention", request_handle=request.handle, flags=snapshot["active_flags"],
             next_action="Use the existing native terminal; no approval/input reply is provided here.")
        return
    result = None
    if snapshot["state"] in TERMINAL:
        result = request.result()
    elif args.wait_seconds > 0:
        try:
            result = request.wait(timeout=args.wait_seconds, interval=0.5)
        except ClientError as error:
            if error.code != "wait_timeout":
                raise
            emit("wait-ended", request_handle=request.handle, native=request.native,
                 error=error.as_dict(), next_action="Keep this handle and run read later; do not submit again.")
            return
    if result is None:
        emit("not-terminal", request_handle=request.handle,
             next_action="Run read with this original handle later; the native request continues.")
        return
    emit("result", result=result)
    if result["state"] == "completed":
        try:
            emit("generated-inert", generated=request.generated(item_id=args.item_id))
        except ClientError as error:
            emit("generated-unavailable", request_handle=request.handle, error=error.as_dict(),
                 next_action="Inspect messages/observed item IDs. Malformed whole JSON is a normal refusal; no fence guessing or replay.")
    descriptors = result["artifacts"]
    if not descriptors:
        emit("artifacts", registered=[], next_action="No registered artifact is normal; inline code is not an Agent-created file.")
    elif args.artifact_first:
        artifact = request.artifact(descriptors[0]["id"])
        emit("artifact-inert", descriptor=artifact.descriptor, retrieved_bytes=len(artifact.data),
             saved=False, executed=False)
    else:
        emit("artifacts", registered=descriptors, retrieved=False,
             next_action="Explicit --artifact-first reads the first returned registered descriptor, without save/execute.")


def main():
    parser = argparse.ArgumentParser(description="Existing-policy Sandbox workflow; submit performs real Agent work")
    parser.add_argument("--policy", required=True, help="Reviewed private policy supplied by the existing operator")
    actions = parser.add_subparsers(dest="action", required=True)
    inspect = actions.add_parser("inspect", help="List visible references and optionally inspect one selected Profile")
    inspect.add_argument("--profile", help="Optional visible Profile name for bounded metadata inspection")
    inspect.add_argument("--thread", help="Optional matching admitted Thread for recovery metadata")
    submit = actions.add_parser("submit", help="Submit exactly once to an explicitly selected existing Thread")
    submit.add_argument("--profile", required=True)
    submit.add_argument("--thread", required=True)
    submit.add_argument("--message", required=True, help="Explicit selected request text, not a file path")
    submit.add_argument("--context", action="append", default=[])
    submit.add_argument("--resume", action="store_true", help="Explicit same-ID resume inside the submit call")
    read = actions.add_parser("read", help="Reconnect one original published handle, without resubmission")
    read.add_argument("--handle", required=True)
    for action in (submit, read):
        action.add_argument("--wait-seconds", type=float, default=0, help="Optional bounded read-only wait, 0..60")
        action.add_argument("--item-id", help="Optional exact observed generated-result message item")
        action.add_argument("--artifact-first", action="store_true", help="Explicitly retrieve first returned registered artifact")
    args = parser.parse_args()
    seconds = getattr(args, "wait_seconds", 0)
    if not math.isfinite(seconds) or not 0 <= seconds <= 60:
        parser.error("--wait-seconds must be finite and within 0..60")
    if args.action == "inspect" and args.thread and not args.profile:
        parser.error("inspect --thread also requires --profile")
    try:
        policy = OperatorPolicy.load(args.policy)
        with Client(LocalTransport(policy), scoped_sessions=True) as client:
            if args.action == "inspect":
                profiles = [profile.name for profile in client.profiles()]
                sessions = [{"profile": session.profile, "thread_id": session.thread_id,
                             "session_id": session.session_id,
                             "main_activation": session.main_activation} for session in client.sessions()]
                emit("selection", profiles=profiles, sessions=sessions, submitted=False,
                     next_action="Select an existing matching Profile/Thread. If empty, stop and ask the operator; do not invent values.")
                if args.profile:
                    emit("profile-inspection", metadata=client.profile(args.profile).inspect(thread_id=args.thread),
                         submitted=False)
                return 0
            if args.action == "submit":
                session = client.attach(args.profile, args.thread)
                request = session.submit(args.message, context=args.context, resume=args.resume)
                emit("ack", request_handle=request.handle, native=request.native,
                     request_sha256=request.request_sha256, main_activation=session.main_activation,
                     acceptance="native_acknowledged", execution_state="not_polled")
                emit("unrelated-calculation", sum_zero_to_one_hundred=sum(range(101)))
            else:
                request = client.request(args.handle)
            inspect_request(request, args)
        emit("closed", client_closed=True, native_cancelled=False)
        return 0
    except (ClientError, WorkbenchError) as error:
        emit("error", error=error.as_dict(),
             next_action="Preserve all known handle/native IDs and consult the existing operator/native terminal; never blindly resend.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
