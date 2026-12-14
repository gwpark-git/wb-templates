# A fixed free-diffusion calculation

Run from the `agent-interface` source directory in a private POSIX environment. This example uses the standard library and the local package. Only the operator selects the class, code and temporary directory.

```python
import sys, tempfile, time
sys.path.insert(0, "examples")
from wb_diffusion_demo.solver import FreeDiffusion
from wb_interactive import LocalClient

with tempfile.TemporaryDirectory() as work:
    client = LocalClient(work, allowed_operations=("free_diffusion",), adapters=(FreeDiffusion,))
    task = client.submit({
        "operation": "free_diffusion",
        "parameters": {"D": 0.5, "dt": 0.02, "q": 1.0, "walkers": 8192, "steps": 100, "seed": 1729},
        "inputs": {"resources": {}},
        "policy": {"execution": "sandbox", "data_access": "registered-read-only"}
    })
    for _ in range(300):
        if client.status(task)["state"] in {"succeeded", "failed", "cancelled"}:
            break
        time.sleep(0.1)
    else:
        raise TimeoutError("Check the original job before retrying")
    result = client.result(task)
    assert result["state"] == "succeeded"
    print(result["result"]["columns"], result["result"]["rows"][-1])
```

The example advances independent unwrapped paths in three dimensions. Each coordinate has a Gaussian increment with variance `2 D dt`. Units are µm and seconds. At each time it reports the mean squared displacement and the sample average of `cos(q Δx)`, together with the respective references `6 D t` and `exp(-D q² t)`. At two seconds these references are 6 µm² and approximately 0.367879. Standard errors use the sample variance divided by the number of paths. Different rows share the same paths. This test has no interactions, periodic cell, solvent, hydrodynamics or collective observable.

Run `python3 -B -m unittest discover -s tests` for the worker and numerical checks. Paths, number of steps and parameters are bounded by the adapter. A short demonstration cannot validate a many-particle model.
