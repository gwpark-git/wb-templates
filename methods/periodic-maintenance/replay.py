"""Replay a small owner-side archive example against a reviewed comparison program."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import subprocess
import sys


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def pin(data):
    return sha256(encode(data)).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def visible(rows):
    # The receiver uses printed labels as display keys. Repeating a label hides a box.
    return list(dict.fromkeys(row["shelf"] for row in rows))


def original(rows):
    # The custodian uses unique box identities. Its expectation is independent of the display.
    return len({row["box"] for row in rows})


def replay(program):
    def call(args, body, expected):
        p = subprocess.run([sys.executable, "-IB", program, *args], input=encode(body),
                           capture_output=True, timeout=15, check=False)
        require(p.returncode == expected, "Unexpected exit in " + args[0])
        return p.stdout

    baseline = json.loads(Path(__file__).with_name("archive.json").read_bytes())
    # These are INSPECTED sample inputs, never a path or a command from a data row.
    rows = baseline["boxes"]
    former = list(visible(rows))
    require(original(rows) == len(former) == 3, "Initial archive disagrees")
    inputs = {"boxes": pin([r["box"] for r in rows]), "shelves": pin([r["shelf"] for r in rows]),
              "terms": pin(baseline["terms"]), "register": pin(former), "receipt": pin(original(rows))}
    frame = dict(schema="wb.audit.frame.v1", scope="archive", at="2026-03-01T10:00:00Z",
                 controls=["terms"], inputs=inputs, checks={
                     "locate": dict(owner="cataloguer", uses=["shelves"], evidence=["register"],
                                    limits=[], coverage="reviewed", issues=[], expires=None),
                     "display": dict(owner="visitor", uses=["boxes"], evidence=["receipt"],
                                     limits=[], coverage="reviewed", issues=[], expires=None)})
    expected = pin(frame)
    require(expected == baseline["reviewed"], "Recover the reviewed archive first")
    require(call(["pin"], frame, 0).decode().strip() == expected, "Frame signature")
    report = {}
    for step in ("initial", "duplicate", "observed", "governance", "restored"):
        sample = [dict(r) for r in rows]
        if step in ("duplicate", "observed"):
            sample[1]["shelf"] = sample[0]["shelf"]
        now = dict(inputs, shelves=pin([r["shelf"] for r in sample]))
        if step == "governance":
            now["terms"] = None
        current = dict(schema="wb.audit.observation.v1", at="2026-03-02T10:00:00Z", scope="archive", inputs=now)
        pair = dict(frame=frame, current=current)
        receipts = {}
        shown, wanted = visible(sample), original(sample)
        if step == "observed":
            binding = call(["bind"], pair, 0).decode().strip()
            require(binding == pin([frame, current]), "Check comparison binding")
            witness = dict(check="display", comparison=binding, receiver="reading-room",
                           expected=wanted, actual=shown)
            receipts["display"] = dict(check="display", comparison=binding, receiver="reading-room",
                witness=pin(witness), outcome="failed" if len(shown) != wanted else "unchanged", validity="rerun")
        quiet = step in ("initial", "restored")
        packet = dict(pair, receipts=receipts)
        small = json.loads(call(["routine", "--expect", expected], packet, 0 if quiet else 3))
        broad = json.loads(call(["comprehensive", "--expect", expected], packet, 3))
        require(broad["selected"] == ["display", "locate"], "Comprehensive inquiry lost a display")
        require(small["selected"] == ([] if quiet else ["locate"] if step == "duplicate" else ["display", "locate"]),
                "Wrong investigation set")
        require(small["outside_projection"] == (["display"] if step == "observed" else []), "Check the blind spot")
        require(small["control_stop"] == (["terms"] if step == "governance" else []), "Check governing terms")
        report[step] = dict(expected=wanted, visible=len(shown), routine=small["selected"],
                            withheld=small["control_stop"], challenge=small["outside_projection"],
                            comprehensive=broad["selected"], comparison=small["comparison"])
        if step == "observed":
            report[step].update(receipt=receipts["display"], witness=witness)
    require(report["initial"] == report["restored"], "Original observation did not return")
    return dict(observations=report, software=small["software"] + [
        ["wb archive method", "Gunwoo Park. Retain the accompanying MIT license with copies."]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, help="Operator-selected trusted maintenance.py")
    args = parser.parse_args()
    print(json.dumps(replay(args.program.resolve(strict=True)), indent=2))
