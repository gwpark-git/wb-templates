"""Independent deterministic checks of the optional fixed adapter."""
import math
from pathlib import Path
import random
import statistics
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from wb_diffusion_demo.solver import FreeDiffusion


class Example(unittest.TestCase):
    def test_scientific_check(self):
        from types import SimpleNamespace
        args = dict(D=.75, dt=.03, q=1.1, walkers=512, steps=4, seed=321)
        solve = lambda: FreeDiffusion().execute(args, SimpleNamespace(progress=lambda x: None))
        result, blobs = solve()
        self.assertEqual((result, blobs), solve())
        samples = []
        gen = random.Random(args["seed"])
        for _ in range(args["walkers"]):
            xyz = [0., 0., 0.]
            for _ in range(args["steps"]):
                for i in range(3):
                    xyz[i] += gen.gauss(0, math.sqrt(2*args["D"]*args["dt"]))
            samples.append((math.fsum(v**2 for v in xyz), math.cos(args["q"]*xyz[0])))
        row = result["rows"][-1]
        for offset, values in zip((1,4), zip(*samples)):
            self.assertAlmostEqual(row[offset], statistics.fmean(values), places=13)
            self.assertAlmostEqual(row[offset+1], statistics.stdev(values)/math.sqrt(len(samples)), places=13)
        self.assertAlmostEqual(row[3], 6*.75*.12)
        self.assertAlmostEqual(row[6], math.exp(-.75*1.1**2*.12))
        args["q"] = 0
        self.assertTrue(all(r[4:]==[1.,0.,1.] for r in solve()[0]["rows"]))
        args.update(q=2.,D=0.)
        self.assertTrue(all(r[1:]==[0,0,0,1,0,1] for r in solve()[0]["rows"]))

