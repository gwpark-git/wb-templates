# Use the wb-python SDK

The November public collection documented a separately supplied wb-python 0.2.0 runtime. This collection includes the source and build metadata for the 0.10.0 SDK. Install the `wb-python` project, import `wb_python`, or invoke `wb-python` from its environment. Start with one local question before connecting a workspace. [SDK entry](../wb-python/README.md) · [SDK interface guide](../wb-python/docs/SDK.org)

## Validate a request

On POSIX with Python 3.11+ and the build requirements from the included `pyproject.toml`, run the following from the collection root in your chosen virtual environment. For an offline installation, provide the build requirements locally. The base SDK has no third-party runtime dependency.

```sh
python3 -m pip install --no-index --no-build-isolation ./wb-python
printf '%s\n' '{"message":"Compare repeat measurements","context":[]}' | wb-python validate
```

The second command prints the normalized request and exits successfully.

```json
{"schema":"wb.python.v1","message":"Compare repeat measurements","context":[]}
```

It creates no native receipt. Add `"schema":"future"` to the input and the command exits with status 3, error code `unsupported_schema` and `acceptance_unknown: false`. Use a supported schema and validate again. If installation fails in an offline environment, check the local Python and build-backend versions against the [package metadata](../wb-python/pyproject.toml).

## Choose an operating interface

| Task | Inputs and owner | Observable outcome and recovery |
|---|---|---|
| Inspect Profiles or attach to a Thread | Approved workspace, pinned Profile helper, selected Profile and native Thread. For native readback the operator supplies the socket and allowed scope. | Check the selected identity before work. A denied or stale binding requires the appropriate owner to resolve it. [Reader guide](../wb-python/docs/READER_GUIDE.org) |
| Recover an existing result | Keep the original receipt, receipt directory, helper digest, selected Profile, native Thread, allowed caller and socket. Run the package example with those original values. | Status and events can be read first. A terminal operation may have a result. An uncertain submission warrants original-ID readback before another effect. [Read-only example](../wb-python/examples/receipt_readback.py) |
| Request help from another role | A compatible managed installation with an admitted assignment or a host/source visit grant determines eligible roles and sources. A role file is an editable definition. | Verify who actually received the task. Recover the host's answer by operation ID. A visit return and a managed Sub handoff have different recipients. [Three-role example](../examples/affiliated-agents/README.md) |
| Select an API provider or a remote client | Use the SDK guide to select declared optional dependencies, provider credentials or the jointly configured endpoint and client. | Check the actual environment and authorized operation. SDK installation alone creates no provider or endpoint. [Interface guide](../wb-python/docs/SDK.org) · [Remote contract](../wb-python/docs/REMOTE.org) |

## Jupyter integration in wb-applications

Notebook, Host Client and interactive Studio deployments supply their own runtime, application configuration and access policy. A script can use the local SDK without a browser. The [workspace creation kit](../wb-studio/README.md) writes files for inspection before any separately configured deployment.

[Functional reference](collection-guide/_reference.md) · [Release comparison](changes-0.6.0.md) · [Documentation provenance](../provenance/DOCUMENTATION_PROVENANCE.json)
