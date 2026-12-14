"""Fixed worker for allowlisted operations. Never imports or executes request code."""
from __future__ import annotations

if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import math
import platform
from pathlib import Path
import sys

from wb_interactive.contracts import (RECIPE_SCHEMA, RESULT_SCHEMA, TERMINAL,
                                      ProtocolError, validate_task)
from wb_interactive.storage import atomic_json, encoded, event, locked, no_links, read_json, sha, now
from wb_interactive.adapters import AdapterContext, load_registration, validate_payloads


class Cancelled(Exception):
    pass


def progress(directory, value):
    with locked(directory):
        state = read_json(directory / "state.json")
        if state["state"] == "cancelling":
            raise Cancelled
        if state["state"] in TERMINAL:
            raise Cancelled
        state["progress"] = value
        state["updated_at"] = now()
        atomic_json(directory / "state.json", state)


def integrate(parameters, directory):
    rate, upper, steps = (parameters[key] for key in ("rate", "upper", "steps"))
    h = upper / steps
    total = 0.5 * (1.0 + math.exp(-rate * upper))
    # Chunking provides bounded cooperative-cancellation/progress intervals.
    for start in range(1, steps, 10_000):
        end = min(start + 10_000, steps)
        total += math.fsum(math.exp(-rate * (i * h)) for i in range(start, end))
        progress(directory, min(end / steps, 0.99))
    integral = h * total
    analytic = upper if rate == 0 else -math.expm1(-rate * upper) / rate
    x = [upper * i / 100 for i in range(101)]
    result = {"integral": integral, "analytic_integral": analytic,
              "absolute_error": abs(integral - analytic),
              "series": {"x": x, "y": [math.exp(-rate * value) for value in x]}}
    code = ("# Inert review artifact; this task executed the fixed numerical backend.\n"
            "import math\n"
            f"rate, upper, steps = {rate!r}, {upper!r}, {steps!r}\n"
            "h = upper / steps\n"
            "integral = h * (0.5 * (1 + math.exp(-rate * upper))\n"
            "    + math.fsum(math.exp(-rate * i * h) for i in range(1, steps)))\n")
    return result, [("numerical_result", "application/json", encoded(result)),
                    ("proposed_code", "text/x-python", code.encode())]


def plot_recipe(spec):
    inputs, parameters = spec["inputs"], spec["parameters"]
    recipe = {"schema": RECIPE_SCHEMA, "operation": "plot",
              "dataset_id": inputs["dataset_id"], **parameters}
    code = ("# Review-only generated proposal. Do not exec this text automatically.\n"
            "# Use validate_plot_recipe / apply_plot_recipe with explicit approval.\n"
            "from wb_plot_styles import style_context\n"
            f"with style_context(color_mode={parameters['color_mode']!r}):\n"
            f"    ax.plot(local_data[{parameters['x']!r}], local_data[{parameters['y']!r}])\n")
    return {"recipe": recipe, "executed": False}, [
        ("plot_recipe", "application/json", encoded(recipe)),
        ("proposed_code", "text/x-python", code.encode())]


def run(directory):
    directory = no_links(directory)
    try:
        with locked(directory):
            state = read_json(directory / "state.json")
            if state["state"] in TERMINAL:
                return
            if state["state"] == "cancelling":
                raise Cancelled
            spec = read_json(directory / "request.json")
            if sha(encoded(spec)) != state["request_sha256"]:
                raise ProtocolError("request_integrity_error", "The persisted request differs from its submission hash.")
            operator = read_json(directory / "operator.json")
            if sha(encoded(operator)) != state["operator_sha256"]:
                raise ProtocolError("operator_integrity_error", "The persisted operator configuration changed after submission.")
            spec = validate_task(spec, operator["allowed_operations"],
                                 adapter_entries=operator["adapters"], resources=operator["resources"])
            state["state"] = "running"
            event(state, "worker_started")
            atomic_json(directory / "state.json", state)
        progress(directory, 0.01)
        adapter_provenance = {}
        if spec["operation"] == "integrate_decay":
            result, payloads = integrate(spec["parameters"], directory)
        elif spec["operation"] == "plot_recipe":
            result, payloads = plot_recipe(spec)
        else:
            entry = operator["adapters"][spec["operation"]]
            adapter = load_registration(entry)
            context = AdapterContext(spec["inputs"]["resources"], operator["resources"],
                                     lambda fraction: progress(directory, fraction))
            result, payloads = adapter.execute(spec["parameters"], context)
            adapter_provenance = {"adapter_source_sha256": entry["source_sha256"],
                                  "adapter_support_sha256": {Path(name).name: digest
                                                              for name, digest in entry["support_sha256"].items()},
                                  "resource_sha256": context.reads,
                                  "adapter_result_kind": entry["manifest"]["result_kind"]}
        validate_payloads(result, payloads)
        # Cancellation/completion share the same short lock. A cancelled terminal
        # state cannot later be overwritten by a worker success.
        with locked(directory):
            state = read_json(directory / "state.json")
            if state["state"] == "cancelling" or state["state"] in TERMINAL:
                raise Cancelled
            artifacts = []
            for artifact_id, media_type, data in payloads:
                path = no_links(directory / ("artifact-" + artifact_id))
                with path.open("xb") as stream:
                    stream.write(data)
                artifacts.append({"id": artifact_id, "media_type": media_type,
                                  "bytes": len(data), "sha256": sha(data)})
            source_files = sorted(Path(__file__).parent.glob("*.py"))
            record = {"schema": RESULT_SCHEMA, "task_id": state["task_id"], "state": "succeeded",
                      "result": result, "artifacts": artifacts, "error": None,
                      "validation": {"request": "passed", "operation_allowlist": "passed"},
                      "execution": {"fixed_backend_operation_executed": True,
                                    "generated_code_executed": False,
                                    "host_execution_permitted": False},
                      "output_approval": "not-recorded",
                      "provenance": {"request_sha256": state["request_sha256"],
                                     "operation": spec["operation"], "parameters": spec["parameters"],
                                     "policy": spec["policy"], "interface_version": "0.2.0",
                                     "python_version": platform.python_version(),
                                     "implementation": platform.python_implementation(),
                                     "source_sha256": {p.name: sha(p.read_bytes()) for p in source_files},
                                     "completed_at": now(), "generated_code_executed": False,
                                     "backend": "fixed-local-worker", **adapter_provenance}}
            atomic_json(directory / "result.json", record)
            state["state"] = "succeeded"
            state["progress"] = 1.0
            event(state, "task_succeeded")
            atomic_json(directory / "state.json", state)
    except Exception as error:
        with locked(directory):
            state = read_json(directory / "state.json")
            if state["state"] in TERMINAL:
                return
            if isinstance(error, Cancelled) or state["state"] == "cancelling":
                state["state"] = "cancelled"
                event(state, "task_cancelled")
            else:
                state["state"] = "failed"
                state["error"] = (error.as_dict() if isinstance(error, ProtocolError)
                                  else {"code": "execution_failed", "message": "The fixed backend operation failed."})
                event(state, "task_failed")
            atomic_json(directory / "state.json", state)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
