# Endpoint compatibility gate

The Host operator supplies a separately reviewed wb-client wheel for conformance.

Use a temporary test environment with an independently obtained and verified
frozen wb-client wheel. Install with `--no-index --no-deps`. Set
`PYTHONPATH` to absolute paths to the Sandbox Python project and its tests.
Use the environment's Python to run `compatibility/v1/check_endpoint.py` from
any working directory. Print the imported Client version and path in the run
record. Run once per supported frozen release and once per new candidate. Pin
the installed wheel hash, test source and Sandbox source in the run record.

This test imports the real Endpoint, Workbench, ArtifactAccess and receipt code.
Native RPC and Profile authority are represented by synthetic fixtures. Wire
and result assertions are defined independently of the Client's serializer.
The Client's own independent response fixtures cover malformed and uncertain
replies. Run the Sandbox test suite separately with its direct Endpoint deny
tests. Normal wb operation and its standalone test suite require no Client.

When updating the Endpoint, retain golden behavior for existing Clients.
Fix the wire adapter if a previously valid fixture breaks. Avoid changing frozen
Client source or expected outcomes to accommodate implementation changes.
Maintain native identity scope, handles, admitted operation set and error effects.
Preserve explicit proof and migration decisions for any security retirement or
protocol transition. A local fixture pass cannot establish deployed SSH, Host
storage boundaries or live native behavior.
