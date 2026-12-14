"""Check both invented projects with an explicitly chosen, trusted Plugin."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def run(cli, folder):
    checks = []

    def call(*args, expected=0):
        proc = subprocess.run([sys.executable, "-IB", cli, *args], cwd=folder, capture_output=True,
                              text=True, timeout=30)
        if proc.returncode != expected or (expected and proc.stdout) or "Traceback" in proc.stderr:
            raise ValueError(f"{args[0]} returned {proc.returncode} {proc.stderr[:200]}")
        checks.append([str(args[0]), proc.returncode])
        return json.loads(proc.stdout)["result"] if not expected else None

    def write(name, data):
        with (folder / name).open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False)

    def verify(ok, reason):
        if not ok:
            raise ValueError(reason)

    ref = ROOT / "reference"
    arc = ROOT / "archive"
    blank = call("init", ref / "template.json", "empty", "--project", "trial", "--audience", "editors")
    verify(blank["entries"] == 0, "expected an empty project")
    call("init", ref / "template.json", "first", "--records", ref / "records.json")
    expected = {"relations": 5, "claims": 13, "relevance": 14, "methods": 1, "coverage": 1, "reuse": 1}
    for view, size in expected.items():
        current = call("matrix", "first", view)
        verify(current["matched"] == size, f"check the {view} population")
        if view == "claims":
            verify(all(not row["advisory"] for row in current["rows"]), "advice is separate")
        if view == "coverage":
            verify(set(current["unassessed"]) == {"intake-step", "review-step", "release"},
                   "missing coverage must stay explicit")
    single = call("matrix", "first", "impact", "--without", "log")
    verify(single["matched"] == 2, "wrong impact")
    before = next(r for r in single["rows"] if r["id"] == "repeat")
    verify(before["after"]["available_routes"] == ["parser"], "lost the alternate route")
    joint = call("impact", "first", "--without", "log", "--without", "rerun")
    verify(not joint["changes"]["repeat"]["after"]["evidence_complete"], "two routes lost")
    challenge = call("show", "first", "release", "--without", "caution")["assessment"]
    verify(challenge["withdrawn_challenges"] == ["caution"] and challenge["status"] == "conflict",
           "challenge disappeared")
    terms = call("show", "first", "repeat", "--without", "terms")["assessment"]
    verify(len(terms["available_routes"]) == 2 and not terms["evidence_complete"], "missing limit")
    coverage = call("matrix", "first", "coverage", "--without", "log")
    verify(coverage["rows"][0]["availability"] == "incomplete" and
           coverage["assessments"]["repeat"]["status"] == "review", "confused observation and conclusion")
    reading = call("ask", "first", ref / "question.json")["assessment"]
    verify(reading["inherited_objections"] == ["caution"] and not reading["evidence_complete"],
           "a new question must show both issues")
    verify(call("context", "first", "repeat", "--budget", "15")["preview"] is None,
           "the cutoff must never truncate the required packet")
    verify(call("find", "first", "key")["ambiguous"], "alias collision hidden")
    verify(call("find", "first", "KEY", "--within", "submission")["matches"] == ["intake-key"],
           "wrong alias context")
    verify(len(call("compare", "first", "intake", "review")) == 1, "missing directed comparison")
    verify(not call("compare", "first", "review", "intake"), "invented inverse")
    for known, effective, item in [(1, 1, "old"), (3, 1, "log"), (5, 1, "log"), (5, 4, None)]:
        row = call("history", "first", "intake", "--known", str(known), "--effective", str(effective))
        verify([r["item"] for r in row["visible"]] == ([item] if item else []), "wrong history cutoff")
    call("init", arc / "template.json", "wrong", "--records", ref / "records.json", expected=2)
    verify(not (folder / "wrong").exists(), "invalid project left files")

    # A previous project has a notebook and two releases. Only an explicit extract is read.
    prior = folder / "existing"
    prior.mkdir()
    original = {"notebook.ipynb": '{"cells":[],"nbformat":4,"nbformat_minor":5,"metadata":{}}',
                "register.txt": "first register\nsecond register\n"}
    for path, content in original.items():
        (prior / path).write_text(content, encoding="utf-8")
    data = json.loads((ref / "records.json").read_text())
    data["project"] = "previous"
    data["items"][0].update(source="register.txt", locator="line 1",
                            revision=hashlib.sha256((prior / "register.txt").read_bytes()).hexdigest())
    write("selected.json", data)
    call("init", ref / "template.json", "existing/reader", "--records", "selected.json")
    call("init", ref / "template.json", "existing", "--records", "selected.json", expected=2)
    data["items"][0].update(locator="line 2")
    write("updated.json", data)
    call("revise", "existing/reader", "existing/next", "--records", "updated.json")
    diff = call("diff", "existing/reader", "existing/next")
    verify(diff["changed"] == ["raw"], "wrong item changed")
    verify(call("show", "existing/reader", "raw")["record"]["locator"] == "line 1", "history overwritten")
    verify(all((prior / p).read_bytes() == v.encode() for p, v in original.items()), "original changed")

    result = call("init", arc / "template.json", "shelves", "--records", arc / "records.json")
    verify(set(result["views"]) == {"occupancy", "locator", "stock"} and not result["outcomes"],
           "reference method leaked into the archive")
    verify(call("matrix", "shelves", "occupancy")["rows"] ==
           [dict(bay="east", count=2, total=3), dict(bay="west", count=1, total=4)], "wrong allocation")
    for loss, east in [("c", 3), ("c1", 2)]:
        allocation = call("matrix", "shelves", "occupancy", "--without", loss)
        verify([(r["bay"], r["total"]) for r in allocation["rows"]] == [("east", east), ("west", 4)],
               "confused slip and carton")
    verify(call("matrix", "shelves", "locator")["matched"] == 3, "missing carton")
    verify(sum(r["count"] for r in call("matrix", "shelves", "stock")["rows"]) == 7, "incorrect stock")
    verify([r["record"]["id"] for r in call("walk", "shelves", "r1", "--depth", "2")["edges"]] == ["a", "c"],
           "invented an edge")
    call("matrix", "shelves", "claims", expected=2)
    rows = json.loads((arc / "records.json").read_text())
    rows["links"][0].update(subject="c1", object="r1")
    write("reversed.json", rows)
    call("validate", arc / "template.json", "--records", "reversed.json", expected=2)
    return dict(passed=len(checks), expected_refusals=sum(int(code != 0) for _, code in checks),
                projects=["blank", "reference", "previous", "archive"],
                operations=checks, license_summary=[
                    ["Method and checks", "Gunwoo Park. Retain the MIT grant in LICENSE and NOTICE.md."],
                    ["Python", "Use the interpreter LICENSE and bundled notices."]])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--plugin", required=True, type=Path, help="Trusted wb-ontology package root")
    cli = parser.parse_args().plugin.resolve(strict=True) / "scripts/ontology.py"
    with tempfile.TemporaryDirectory() as place:
        print(json.dumps(run(cli, Path(place).resolve()), indent=2))
