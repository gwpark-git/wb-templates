"""No global wb command; every effect is an explicitly selected stage."""
import argparse
import json
import sys

from . import engine


def main(argv=None):
    """Parse one explicit stage, write any requested result and return its CLI status."""
    parser = argparse.ArgumentParser(prog="python -m wb_documentation")
    parser.add_argument("stage", choices=("discover", "plan", "build", "publication-qa", "review", "report", "register", "verification-gate", "impact"))
    parser.add_argument("--task")
    parser.add_argument("--output")
    parser.add_argument("--package")
    parser.add_argument("--publisher-root")
    parser.add_argument("--quarto")
    parser.add_argument("--authorization")
    parser.add_argument("--recipe", default=engine.RECIPE)
    parser.add_argument("--receipt")
    parser.add_argument("--baseline")
    args = parser.parse_args(argv)
    if args.stage != "discover" and not args.task:
        parser.error("--task is required")
    try:
        if args.stage == "discover":
            result = engine.discover()
        elif args.stage == "plan":
            result = engine.plan(args.task)
        elif args.stage == "build":
            if not all((args.output, args.publisher_root, args.quarto)):
                parser.error("build requires --output, --publisher-root and --quarto")
            result = engine.build(args.task, args.output, args.publisher_root, args.quarto)
        elif args.stage == "publication-qa":
            if not args.package or not args.publisher_root:
                parser.error("publication-qa requires --package and --publisher-root")
            result = engine.publication_qa(args.task, args.package, args.publisher_root)
        elif args.stage in ("review", "report"):
            result = engine.review(args.task, args.receipt, args.package)
        elif args.stage == "verification-gate":
            result = engine.verification_gate(args.task, args.authorization, args.recipe)
        elif args.stage == "impact":
            if not args.baseline:
                parser.error("impact requires --baseline (prior plan or build JSON)")
            result = engine.impact(args.task, args.baseline)
        else:
            result = engine.register(args.task, args.package)
        if args.output and args.stage != "build":
            engine.save_json(args.output, result)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if result.get("status") in ("failed", "blocked"):
            return 2
        return 0
    except (engine.DocumentationError, ValueError, KeyError, OSError) as exc:
        print(json.dumps({"status": "failed", "code": getattr(exc, "code", "invalid-input"), "message": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
