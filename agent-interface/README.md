# wb agent–interactive interface

[AI-generated text](#diagram-credit) · Project direction by **Gunwoo Park**

A small, client-neutral task interface for interactive scientific applications.
`wb_interactive` supplies strict JSON contracts, asynchronous local workers,
status/result retrieval, cooperative cancellation, verified artifacts and an
explicitly approved, in-memory plot recipe selector. No Jupyter, AI provider,
paid model, scientific library or network service is required by this package.

[한국어](README.ko.md) / [Architecture, contract and security boundaries](docs/ARCHITECTURE.org) /
[License](LICENSE) / [Attribution](NOTICE.md) / [Provenance](provenance.json)

## An optional simulation example

The [free-diffusion adapter](examples/wb_diffusion_demo/solver.py) uses a seeded, private random stream and independent unbounded three-dimensional Brownian trajectories. Register the example class explicitly in a trusted process. The wheel contains only `wb_interactive`. The [example and checks](examples/wb_diffusion_demo/README.md) stay in the source distribution. Client data never chooses the module.

## Install and run

Python 3.11+ on POSIX is required by the local adapter (`fcntl`, `O_NOFOLLOW`).
From a copied child in your chosen environment:

```sh
python3 -m pip install .
python3 -B -m unittest discover -s tests -v
```

```python
import time
from wb_interactive import LocalClient

client = LocalClient("my-new-task-store", allowed_operations=("integrate_decay", "plot_recipe"))
task_id = client.submit({
    "operation": "integrate_decay",
    "parameters": {"rate": 1.25, "upper": 4.0, "steps": 10000},
    "policy": {"execution": "sandbox", "data_access": "synthetic"},
})
while client.status(task_id)["state"] not in {"succeeded", "failed", "cancelled"}:
    time.sleep(0.02)
result = client.result(task_id)
if result["state"] == "succeeded":
    numerical_json = client.artifact(task_id, "numerical_result")
    review_only_python = client.artifact(task_id, "proposed_code").decode()
```

The numerical task integrates `exp(-rate*x)` by a composite trapezoidal rule and
reports its independent analytical reference. Returned Python is review text;
the worker executes only its fixed allowlisted implementation. Notebook calls
need not remain open: a new `LocalClient` can retrieve a completed task from the
same store. `cancel(task_id)` requests cancellation; poll until `cancelled` or
another terminal state. A late cancel does not undo already completed work.

`allowed_operations` defaults to empty. The operator must enable capabilities;
the request cannot grant itself more. Per-task inputs are bounded and the local
adapter defaults to two active workers. `start_workers=False` queues a task until
`start(task_id)`; queued cancellation does not launch a worker. A concurrent
capacity race may leave a submitted task queued, requiring an explicit start
retry. This package is a small adapter, not an automatic job scheduler.

## Metadata-only plotting

Submit `plot_recipe` with only approved metadata and a generate-only policy:

```python
task_id = client.submit({
    "operation": "plot_recipe",
    "inputs": {"dataset_id": "local-curve", "columns": ["time", "response"]},
    "parameters": {"x": "time", "y": "response", "color_mode": "monochrome"},
    "policy": {"execution": "generate-only", "data_access": "metadata-only"},
})
```

After completion, `result(task_id)["result"]["recipe"]` is inert structured data.
The trusted client uses `validate_plot_recipe(recipe, approved_metadata)` and
may call `apply_plot_recipe(recipe, local_datasets, approved=True)` after its own
explicit approval decision. Without that argument, application is refused.
Selection stays in memory, performs no expression evaluation, logs no values
and writes no files. The application renders selected values using its plotting
template. Generated code artifacts are never passed to `exec`, `eval` or a shell.

Metadata names are restricted to short plain identifiers in this first edition.
Raw rows, paths, URLs, unknown fields, arbitrary commands and host-execution
policy requests are rejected. The approving application must decide which
metadata are safe to share; column names themselves can be confidential.

## Implemented scope and limits

The local adapter is operational for the two declared operations and has real
subprocess lifecycle, numerical, cancellation, failure and artifact tests.
Version 0.2.0 also supports explicitly registered, operator-reviewed scientific
adapters. See [registered adapters](docs/ADAPTERS.org): `capabilities()` describes
their own parameters, native result kinds and required opaque read-only resources.
Requests cannot register code or choose import/command/filesystem targets.
An authenticated remote transport is **planned**, with the same JSON semantics;
there is no HTTP listener, public port, credential store or remote deployment.
Jupyter is a separate application consuming this package.

The adapter is not an operating-system sandbox. The Python policy string
`sandbox` records intended execution placement; it does not create a container
or revoke filesystem/network permissions. Run the backend under the actual
deployment's restricted account/container. A co-located agent with the same UID
can still inspect that account's mounts, task store and processes. Worker launch
omits the caller's environment/credentials and uses only fixed commands, but
kernel-enforced filesystem and egress restrictions remain deployment duties.

Task records and artifacts persist until their owner applies a retention policy.
Do not place private task stores under a public source tree or commit executed
notebooks containing private outputs. Abrupt process/container loss can leave a
task active: the originating client detects owned worker exits, while a new
client cannot authenticate the liveness of an interrupted old worker. Such a
task needs operator reconciliation; this MVP makes no restart/retry guarantee.

Project direction: Gunwoo Park. Local preparation is not publication.

## What runs when I submit a task?

The client submits a bounded operation, parameters and selected references. A fixed worker handles a validated task. The client can inspect progress and retrieve the recorded result or artifact.

<!-- wb:diagram agent-interface -->
```mermaid
flowchart TD
    accTitle: What runs when I submit a task?
    n_c["Client"]
    n_req["Operation and inputs"]
    n_ok{"Registered operation and valid parameters?"}
    n_no["Refuse before dispatch"]
    n_submit["Submit to the fixed worker"]
    n_status["Follow the assigned task"]
    n_done["Retrieve a result or recorded error"]
    n_c --> n_req
    n_req --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_submit
    n_submit --> n_status
    n_status --> n_done
```
<!-- /wb:diagram -->

Returned code is text. A request cannot choose arbitrary Python, shell commands or paths. A worker under the same account has no independent isolation guarantee.

[Mermaid source](diagrams/agent-interface.mmd)

## Diagram credit

OpenAI Codex (GPT-6) assisted with the English decision guide and drawing on 22 December 2026. Preserve the component license and the notices for any tools you redistribute. GitHub selects its Mermaid renderer.
