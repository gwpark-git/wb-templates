"""Authenticated local transport for a Notebook's registered Sub to invoke visiting agents."""
import argparse
from contextlib import nullcontext

from .contracts import native_id, profile_name
from .errors import WorkbenchError, require
from .managed_broker import StudyServer


class NotebookVisitGateway:
    """Trusted configuration selects the runtime, principal, endpoint and eligible Profile names."""

    actions = frozenset(("discover", "invite", "ask", "status", "return", "recall", "reassign", "cancel"))

    def __init__(self, runtime, *, principal, endpoint, origin):
        self.runtime = runtime
        self.principal = principal
        self.endpoint = endpoint
        require(type(origin) is dict and origin.keys() == {"profile", "activation", "thread", "session"}
                and type(origin["activation"]) is int and origin["activation"] > 0,
                "invalid_policy", "Commission exactly one registered Notebook Sub for this socket.")
        self.origin = dict(profile=profile_name(origin["profile"]), activation=origin["activation"],
                           thread=native_id(origin["thread"]), session=native_id(origin["session"]))
        if not principal or not endpoint:
            raise ValueError("Select the authenticated principal and Notebook endpoint.")

    @staticmethod
    def _public_row(row):
        public = {key: row[key] for key in ("visit", "group", "host", "source", "individual", "operation",
                                             "state", "receipts", "pending", "error", "latest_operation") if key in row}
        if row.get("run"):
            run = row["run"]
            outcome = run.get("result") or {}
            public["run"] = {key: run[key] for key in ("state", "operation") if key in run}
            public["run"]["result"] = {key: outcome[key] for key in ("answer", "disposition", "native_input_sha256", "notebook_reads")
                                       if key in outcome}
        return public

    def handle(self, request):
        require(isinstance(request, dict) and set(request) ==
                {"profile", "activation", "thread", "session", "action", "data"},
                "invalid_contract", "Select a registered Notebook Sub and a visit operation.")
        require(all(request[key] == expected for key, expected in self.origin.items()),
                "permission_denied", "This visit socket is reserved for its commissioned Sub.")
        require(type(request["activation"]) is int and request["activation"] > 0 and
                isinstance(request["action"], str) and request["action"] in self.actions and
                isinstance(request["data"], dict),
                "invalid_contract", "Invalid Notebook visit operation.")
        binding = dict(profile=request["profile"], activation=request["activation"],
                       thread=native_id(request["thread"]), session=native_id(request["session"]),
                       endpoint=self.endpoint)
        try:
            result = self.runtime.execute(request["action"], request["data"], binding=binding,
                                          principal=self.principal)
        except KeyError:
            raise WorkbenchError("visit_not_found", "No original visit operation was found.") from None
        except PermissionError:
            raise WorkbenchError("permission_denied", "The current study or source release is unavailable.") from None
        if request["action"] == "discover":
            result = {**result, "cancel_supported": True}
        if "visits" in result:
            return {**result, "visits": [self._public_row(row) for row in result["visits"]]}
        if "visit" in result:
            return self._public_row(result)
        return result


class NotebookVisitServer(StudyServer):
    """Reuse the managed transport's bounded framing and distinct peer UID checks."""

    @staticmethod
    def dispatch_request(gateway, action, data, *, notebook_cells=False):
        if action == "visit-origin" and data == {}:
            return dict(gateway.origin)
        if action != "visit":
            raise WorkbenchError("unsupported_capability", "Select a Notebook visit operation.")
        return gateway.handle(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Protected VisitRuntime policy")
    parser.add_argument("--socket", required=True)
    parser.add_argument("--client-uid", type=int, required=True)
    parser.add_argument("--principal", required=True)
    parser.add_argument("--endpoint", required=True, help="Session owner's commissioned Notebook endpoint")
    parser.add_argument("--profile", required=True, help="Host Profile of the commissioned Sub")
    parser.add_argument("--activation", type=int, required=True)
    parser.add_argument("--thread", required=True)
    parser.add_argument("--session", required=True)
    args = parser.parse_args(argv)
    from .agent_visits import VisitRuntime

    gateway = NotebookVisitGateway(VisitRuntime(args.config), principal=args.principal,
                                   endpoint=args.endpoint, origin={
                                       key: getattr(args, key) for key in ("profile", "activation", "thread", "session")})
    with NotebookVisitServer(args.socket, args.client_uid, lambda: nullcontext(gateway),
                             notebook_cells=True) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
