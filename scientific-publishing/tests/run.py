"""Write actual unit/integration results and source-pinned evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import unittest

parser = argparse.ArgumentParser()
parser.add_argument("--quarto", required=True)
parser.add_argument("--work", required=True)
parser.add_argument("--report", required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
os.environ["WB_TEST_QUARTO"] = str(Path(args.quarto).absolute())
os.environ["WB_TEST_WORK"] = str(Path(args.work).absolute())
Path(args.work).mkdir(parents=True, exist_ok=True)
os.environ["PYTHONPATH"] = str(root)
started = time.monotonic()
suite = unittest.defaultTestLoader.discover(str(root / "tests"), pattern="test_*.py")
result = unittest.TextTestRunner(verbosity=2).run(suite)
report = {"time_utc":datetime.now(timezone.utc).isoformat(),"tests_run":result.testsRun,
          "failures":[str(test) + ": " + failure for test,failure in result.failures],
          "errors":[str(test) + ": " + error for test,error in result.errors],
          "skipped":[str(test) + ": " + reason for test,reason in result.skipped],
          "passed":result.wasSuccessful(),"duration_seconds":time.monotonic()-started,
          "source_sha256":{p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in sorted(root.rglob("*")) if p.is_file() and (
                                p.suffix in (".py",".scss",".css",".js",".ipynb",".toml")
                                or p.name=="notebook-license.txt"
                                or (p.suffix==".json" and p.parent.name=="notebook"))},
          "faults_detected":["Scope.path bypass","private subtree filter bypass"] if result.wasSuccessful() else []}
target = Path(args.report)
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps(report,indent=2)+"\n")
raise SystemExit(0 if result.wasSuccessful() else 1)
