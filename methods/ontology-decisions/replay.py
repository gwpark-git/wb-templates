"""Reproduce the register lesson with a trusted wb-ontology 0.1.1 or the original 0.1.0. MIT license."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parents[1] / "ontology" / "reference"
SWITCHES = ("log", "rerun", "raw", "terms", "caution")
QUESTIONS = {"repeat", "release", "intake-step", "review-step"}
POLICIES = ((), ("log",), ("rerun",), ("log", "rerun"))
GOALS = ((), ("log", "rerun"), ("log", "rerun", "terms"))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(path):
    check(path.is_file() and not path.is_symlink(), "Expected a regular input")
    return sha256(path.read_bytes()).hexdigest()


def case(reader, model, missing):
    """Check the supplied example against a prediction made from the stated rule."""
    view = reader.Reading(model, sorted(missing))
    repeat = view.results["repeat"]
    reuse = view.results["release"]
    changes = view.impact()["changes"] if missing else {}
    expected = []
    if "raw" not in missing:
        if "log" not in missing:
            expected.append("manual")
        if "rerun" not in missing:
            expected.append("parser")
    enough = bool(expected) and "terms" not in missing
    reached = set()
    if "terms" in missing:
        reached.update(QUESTIONS)
    if missing & {"log", "rerun", "raw"}:
        reached.update(("repeat", "release"))
    if "caution" in missing:
        reached.add("release")
    status_changes = sorted(k for k, v in changes.items() if v["before"]["status"] != v["after"]["status"])
    expected_changes = set() if enough else {"repeat"}
    if "terms" in missing:
        expected_changes.update(("intake-step", "review-step"))
    check(set(changes) == reached and set(status_changes) == expected_changes, "Impact differs")
    check(repeat["available_routes"] == expected, "Conversion routes differ")
    check(repeat["evidence_complete"] is enough, "Conversion evidence differs")
    check(repeat["status"] == ("review" if enough else "unresolved"), "Check status differs")
    check(reuse["status"] == "conflict" and reuse["objections"] == ["caution"], "Objection lost")
    check(reuse["withdrawn_challenges"] == (["caution"] if "caution" in missing else []),
          "Objection history differs")
    check(reuse["evidence_complete"] == (enough and "caution" not in missing), "Reuse evidence differs")
    return dict(missing=sorted(missing), routes=repeat["available_routes"], check=repeat["status"],
                complete=repeat["evidence_complete"], reuse=reuse["status"],
                withdrawn=bool(reuse["withdrawn_challenges"]), reached=sorted(changes),
                changed=status_changes)


def policy_table(cases):
    """Enumerate policies. Lost evidence stays lost during each separate trial."""
    def available(loss):
        return cases[sum(1 << i for i, key in enumerate(SWITCHES) if key in loss)]["complete"]

    rows = []
    for kept in POLICIES:
        absent = {"log", "rerun"} - set(kept)
        tests = [available(absent | {failure}) for failure in ("log", "rerun", "terms")]
        passes = [available(absent) and all(available(absent | {f}) for f in goal)
                  for goal in GOALS]
        rows.append(dict(keep=list(kept), cost=len(kept), tests=tests, passes=passes))
    winners = []
    for i in range(len(GOALS)):
        eligible = [r for r in rows if r["passes"][i]]
        winners.append([r["keep"] for r in eligible if r["cost"] == min(v["cost"] for v in eligible)])
    check(winners == [[["log"], ["rerun"]], [["log", "rerun"]], []], "Optimum differs")
    return dict(rows=rows, winners=winners)


def run(plugin):
    # The caller explicitly selects executable code. Project data cannot select a module.
    plugin = plugin.resolve(strict=True)
    lib = plugin / "scripts"
    sys.path.insert(0, str(lib))
    import wb_ontology as api
    check(Path(api.__file__).resolve().parent == lib / "wb_ontology" and api.VERSION in ("0.1.0", "0.1.1"),
          "Use a trusted copy of wb-ontology 0.1.1 or 0.1.0")
    names = ("template.json", "records.json", "question.json")
    pins = {k: fingerprint(REFERENCE / k) for k in names}
    model = api.Model(api.load(REFERENCE / names[0]), api.load(REFERENCE / names[1]))
    intact = api.Reading(model)
    check(set(intact.results) == QUESTIONS, "Question population differs")
    totals = {k: intact.matrix(k)["matched"] for k in
              ("relations", "claims", "relevance", "methods", "coverage", "reuse")}
    check(list(totals.values()) == [5, 13, 14, 1, 1, 1], "Matrix counts differ")
    links = intact.matrix("relations")["rows"]
    endpoints = {k: sum(k in (v["subject"], v["object"]) for v in links)
                 for k in ("terms", "log")}
    check(endpoints == {"terms": 0, "log": 2}, "Directed endpoints differ")
    asked = intact.ask(api.load(REFERENCE / "question.json"))["assessment"]
    check(asked["inherited_objections"] == ["caution"] and
          asked["alternatives"]["common"] == ["need:receipt"], "New question differs")
    cases = [case(api, model, {k for i, k in enumerate(SWITCHES) if mask & (1 << i)})
             for mask in range(1 << len(SWITCHES))]
    check(case(api, model, set()) == cases[0], "Original assessment changed")
    check(pins == {k: fingerprint(REFERENCE / k) for k in names}, "An input changed")
    return dict(version=api.VERSION, files=pins, switches=list(SWITCHES), totals=totals,
                endpoints=endpoints, cases=cases, policies=policy_table(cases))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--plugin", required=True, type=Path, help="Trusted local wb-ontology directory")
    parser.add_argument("--save", type=Path, help="Write a new comparison file instead of checking the supplied one")
    args = parser.parse_args()
    try:
        results = run(args.plugin)
        text = json.dumps(results, indent=2, sort_keys=True) + "\n"
        if args.save:
            with args.save.open("x", encoding="utf-8", newline="\n") as out:
                out.write(text)
            print("Created", args.save)
        else:
            # The worksheet records the original reader. Keep its exact bytes and
            # require all observations to match under either reviewed edition.
            original = (HERE / "observations.json").read_bytes()
            check(sha256(original).hexdigest() == "79b80e647c96ecf55dff4e77bc26a4cf394d6fb7e0690d02bcb37aedc1208dd2",
                  "Saved worksheet differs from the original edition")
            reference = dict(json.loads(original), version=results["version"])
            expected = json.dumps(reference, indent=2, sort_keys=True) + "\n"
            check(text == expected, "Saved observations differ")
            print("Reader", results["version"], "matched the worksheet recorded with 0.1.0.")
            print("Reproduced all 32 cases, four policies and three goals. Original reading restored.")
        print("Gunwoo Park · MIT · retain both package notices. CPython uses the PSF license.")
    except (OSError, ImportError, ValueError, KeyError) as error:
        parser.exit(2, f"Check refused: {error}\n")


if __name__ == "__main__":
    main()
