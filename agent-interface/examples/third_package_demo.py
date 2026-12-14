"""Register an unrelated package with no changes to core or existing clients."""
from pathlib import Path
import argparse
import json
import time

from mock_adapter import MockScaleAdapter
from wb_interactive import LocalClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new synthetic demonstration directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    resource = args.output / "resource"
    resource.mkdir()
    (resource / "value.json").write_text('{"value": 3.0}\n')
    client = LocalClient(args.output / "tasks", allowed_operations=("mock_scale",),
                         adapters=(MockScaleAdapter,),
                         resources={"sample": {"kind": "mock-scalar", "root": str(resource), "files": ["value.json"]}})
    task_id = client.submit({"operation": "mock_scale", "parameters": {"factor": 2},
                             "inputs": {"resources": {"baseline": "sample"}},
                             "policy": {"execution": "sandbox", "data_access": "registered-read-only"}})
    while client.status(task_id)["state"] not in {"succeeded", "failed", "cancelled"}:
        time.sleep(0.02)
    result = client.result(task_id)
    assert result["state"] == "succeeded", result
    assert result["result"]["scaled"] == 6
    print(json.dumps({"capabilities": client.capabilities(), "result": result}, indent=2))


if __name__ == "__main__":
    main()
