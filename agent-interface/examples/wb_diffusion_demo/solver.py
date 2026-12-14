"""Optional registered free-diffusion demonstration. No file or service inputs."""

from math import cos, exp, sqrt
from random import Random

from wb_interactive.storage import encoded


class FreeDiffusion:
    """Independent 3-D Brownian paths, one origin, one projected wave vector.

    Use a private random stream, exact Gaussian increments and online moments.
    The displacement is unwrapped in an infinite medium. There is no interaction,
    finite periodic box, center-of-mass removal or collective-mode estimator.
    """

    manifest = {
        "operation": "free_diffusion",
        "parameters": {
            "D": {"type": "number", "minimum": 0, "maximum": 100, "default": 1.0, "unit": "µm²/s"},
            "dt": {"type": "number", "minimum": 1e-6, "maximum": 10, "default": 0.02, "unit": "s"},
            "q": {"type": "number", "minimum": 0, "maximum": 100, "default": 1.0, "unit": "µm⁻¹"},
            "walkers": {"type": "integer", "minimum": 2, "maximum": 65536, "default": 4096},
            "steps": {"type": "integer", "minimum": 1, "maximum": 256, "default": 80},
            "seed": {"type": "integer", "minimum": 0, "maximum": 2147483647, "default": 1729}
        },
        "resources": {},
        "result_kind": "free-diffusion-v1",
        "scientific_scope": "Unbounded independent 3-D Brownian paths. Self motion only. No solvent, finite box or interactions."
    }

    def execute(self, parameters, context):
        diffusion, dt, q, count, steps, seed = (parameters[k] for k in ("D", "dt", "q", "walkers", "steps", "seed"))
        sample = Random(seed).gauss
        sigma = sqrt(2 * diffusion * dt)
        # One row per time. Standard errors are across independent paths.
        # Rows at different times share the same paths and are correlated.
        moments = [[0.0, 0.0, 0.0, 0.0] for _ in range(steps)]
        for n in range(1, count + 1):
            x = y = z = 0.0
            for accum in moments:
                x += sample(0, sigma)
                y += sample(0, sigma)
                z += sample(0, sigma)
                r2 = x*x + y*y + z*z
                phase = cos(q*x)
                delta, change = r2 - accum[0], phase - accum[2]
                accum[0] += delta/n
                accum[1] += delta*(r2 - accum[0])
                accum[2] += change/n
                accum[3] += change*(phase - accum[2])
            if n % max(1, (count + 127)//128) == 0:
                context.progress(0.98 * n / count)
        rows = [[0, 0, 0, 0, 1, 0, 1]]
        norm = count*(count-1)
        for step, (msd, m2, fs, f2) in enumerate(moments, 1):
            t = dt*step
            rows.append([t, msd, sqrt(m2/norm), 6*diffusion*t,
                         fs, sqrt(f2/norm), exp(-diffusion*q*q*t)])
        result = {
            "schema": "free-diffusion-v1",
            "parameters": parameters,
            "columns": ["t_s", "MSD_um2", "MSD_SE_um2", "MSD_exact_um2", "Fs", "Fs_SE", "Fs_exact"],
            "rows": rows,
            "scope": self.manifest["scientific_scope"],
            "uncertainty": "Sample SE across independent paths. Times share paths. q is along x."
        }
        return result, [("numerical_result", "application/json", encoded(result))]
