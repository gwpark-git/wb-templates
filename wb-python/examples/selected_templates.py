"""Read one operator-selected catalog and explicitly admitted metadata IDs."""
import argparse
import json

from wb_python import TemplateCatalog


def main():
    parser = argparse.ArgumentParser(description="Read selected inert template metadata")
    parser.add_argument("--catalog", required=True, help="Exact absolute catalog path")
    parser.add_argument("--allow", action="append", default=[], help="Explicit admitted template ID")
    args = parser.parse_args()
    print(json.dumps(TemplateCatalog(args.catalog, allowed_ids=args.allow).list(), indent=2))


if __name__ == "__main__":
    main()
