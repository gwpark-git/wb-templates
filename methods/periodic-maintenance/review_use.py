"""Show which change needs a new review. Uses synthetic labels and two explicitly selected local helpers."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


def pin(value):
    """Fingerprint one invented fact or frame using the audit comparison encoding."""
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(ok, message):
    """Keep the exercise's expected decisions active even under optimized Python."""
    if not ok:
        raise ValueError(message)


def original():
    """The local reader and the caption have separate inputs and a shared access condition."""
    sources = {"rule": "list columns", "recipient": "local-reader", "review": "owner reviewed local use",
               "text": "first table", "proof": "caption observed", "access": "local use only"}
    return dict(schema="wb.audit.frame.v1", scope="example", at="2026-03-01T10:00:00Z",
                controls=["access"], inputs={k: pin(v) for k, v in sources.items()},
                checks={"reader": dict(owner="data-owner", uses=["rule"], limits=["recipient"],
                                       evidence=["review"], coverage="reviewed", issues=[], expires=None),
                        "caption": dict(owner="editor", uses=["text"], limits=[],
                                        evidence=["proof"], coverage="reviewed", issues=[], expires=None)})


def call(helper, arguments, value, code):
    """Send only the small local fixture to the selected program and check its actual exit."""
    proc = subprocess.run([sys.executable, "-IB", helper, *arguments], input=json.dumps(value).encode(),
                          capture_output=True, timeout=10)
    require(proc.returncode == code, "Check the selected helper, input and expected exit")
    return json.loads(proc.stdout)


def compare(audit, intake):
    """Provide each owner only its own facts. Compare the observed actions with separate expected cases."""
    frame = original()
    expected = "0061ee489193283a84b8e747884a079ba179f3449458be2f750cb42d1e2fd8ef"
    require(pin(frame) == expected, "Recover the original example frame first")
    facts = frame["inputs"]
    scope = dict(action="adopt", origin="note", purpose="label columns", recipient="local-reader",
                 authority="local example", capabilities=["label"], data=["synthetic"],
                 inputs=dict(source=facts["rule"], access=facts["access"]))
    prior = dict(scope=scope, disposition="READY_WITH_LIMITS", limitations=["Local reader only"],
                 record_sha256=facts["review"], valid_until=None)
    # Each row changes exactly one fact independently of the preceding row.
    cases = [
        ("same", {}, [], "REUSE_CANDIDATE"),
        ("caption", {"text": pin("edited title")}, ["caption"], "REUSE_CANDIDATE"),
        ("recipient", {"recipient": pin("another-reader")}, ["reader"], "REVIEW_REQUIRED"),
        ("missing-review", {"review": None}, ["reader"], "HOLD"),
        ("missing-access", {"access": None}, ["caption", "reader"], "HOLD"),
        ("unmapped", {"new-rule": pin("an unexamined note")}, [], "REUSE_CANDIDATE"),
    ]
    outputs = {}
    for case, delta, selected, route in cases:
        observed = dict(facts, **delta)
        view = dict(schema="wb.audit.observation.v1", at="2026-03-02T10:00:00Z", scope=frame["scope"], inputs=observed)
        report = call(audit, ["routine", "--expect", expected],
                      dict(frame=frame, current=view, receipts={}), 3 if delta else 0)
        use = dict(scope, recipient="another-reader" if case == "recipient" else "local-reader",
                   inputs=dict(source=observed["rule"], access=observed["access"]))
        request = dict(schema="wb.intake.use.v1", current=use, prior=prior, observed_record_sha256=observed["review"])
        decision = call(intake, [], request, 0 if route == "REUSE_CANDIDATE" else 3)
        require(report["selected"] == selected and report["control_stop"] == (["access"] if case == "missing-access" else []),
                "Unexpected audit selection or shared hold")
        require(report["delta"]["added"] == (["new-rule"] if case == "unmapped" else []), "Check new membership")
        require(decision["route"] == route and decision["authority_granted"] is False and
                decision["runtime"] == "NOT_EXECUTED", "Check the reader disposition and authority")
        outputs[case] = dict(inspect=selected, current_reader=route, new_inputs=report["delta"]["added"],
                             withhold=report["control_stop"], comparison=report["comparison"])
    return dict(cases=outputs, authority_granted=False, software=report["software"] + [
        ["wb Security Intake 0.3.0", "Gunwoo Park. Local use comparison. Retain the package MIT notice."],
        ["wb exercise", "Gunwoo Park. Keep the MIT license beside this example."]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path, help="Reviewed maintenance.py")
    parser.add_argument("intake", type=Path, help="Reviewed security_intake.py")
    args = parser.parse_args()
    print(json.dumps(compare(args.audit.resolve(strict=True), args.intake.resolve(strict=True)), indent=2))
