"""In-process realization of the existing restricted endpoint wire.

Trusted local policy remains the admission authority. This adapter starts no
process/listener and imports no Client or Jupyter package.
"""
from threading import Lock

from .endpoint import Endpoint, OperatorPolicy
from .errors import require
from .wire import encode_response


class LocalTransport:
    """Serialized endpoint exchanges; close owns only this endpoint connection."""

    # In-process pairing only. Older SDKs omit this capability.
    supports_scoped_sessions = True

    def __init__(self, policy, *, branch_research=False):
        require(type(policy) is OperatorPolicy and type(branch_research) is bool
                and (not branch_research or policy.source_path),
                "invalid_policy", "Branch research requires a file-backed local operator policy.")
        self._branch_research = branch_research
        self._endpoint = Endpoint(policy, _local_branch_research=branch_research)
        self._policy_path = policy.source_path
        self._lock = Lock()
        self._closed = False

    def exchange(self, payload: bytes) -> bytes:
        with self._lock:
            require(not self._closed, "transport_closed", "The local transport is closed.")
            require(type(payload) is bytes, "invalid_contract", "Transport payload must be bytes.")
            if self._policy_path:
                # A trusted file-backed deployment can rotate/revoke between
                # prepare, chunk and commit, just like fresh restricted SSH peers.
                from .errors import WorkbenchError
                try:
                    current = OperatorPolicy.load(self._policy_path)
                except WorkbenchError:
                    # No old policy is used on a failed reload.
                    from .wire import decode_request, response
                    from .capacity import OPERATIONS, PROTOCOL
                    req = decode_request(payload, extensions={PROTOCOL: OPERATIONS})
                    return encode_response(response(req["id"], schema=req["schema"],
                        error={"code":"policy_unavailable","message":"Endpoint admission could not be revalidated.",
                               "acceptance_unknown":False}))
                if current != self._endpoint.policy:
                    self._endpoint.close()
                    self._endpoint = Endpoint(current, _local_branch_research=self._branch_research)
            return encode_response(self._endpoint.handle(payload))

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._endpoint.close()

    def __enter__(self):
        with self._lock:
            require(not self._closed, "transport_closed", "The local transport is closed.")
        return self

    def __exit__(self, *_):
        self.close()
