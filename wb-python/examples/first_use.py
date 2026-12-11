"""Backend-free first use: explicit validation, inert parsing and catalog metadata.

Run from the copied wb-python source directory after installing the selected
wb-python and wb-client packages. No Profile/native/SSH/model connection occurs.
"""
import json
from pathlib import Path
import tempfile

from wb_client import Client, parse_generated_result
from wb_python import TemplateCatalog, build_request


class NoExchange:
    def exchange(self, _payload):
        raise AssertionError("The backend-free example must never exchange data")


def main():
    selected = build_request({"message": "Propose an inert scalar function.",
                              "context": ["Synthetic input: one finite number."]})
    proposal = {"schema": "wb.generated-result.v1", "explanation": "Synthetic review text",
                "code": [{"id": "square", "language": "python",
                          "source": "def square(x):\n    return x * x\n"}],
                "dependencies": [], "validation": {"status": "not_run", "evidence": []}}
    generated = parse_generated_result(json.dumps(proposal))
    capabilities = Client(NoExchange()).capabilities()
    with tempfile.TemporaryDirectory(prefix="wb-first-use-") as chosen:
        catalog_file = Path(chosen) / "synthetic-catalog.json"
        catalog_file.write_text(json.dumps({"schema": "wb.templates.catalog.v1",
            "name": "synthetic-input", "version": "1", "templates": [
                {"id": "synthetic", "path": "not-imported", "entry": "README.md",
                 "python_import": None, "status": "metadata-example-only"}]}), encoding="utf-8")
        catalog = TemplateCatalog(catalog_file, allowed_ids=("synthetic",))
        output = {"selected_request": selected.as_dict(), "request_sha256": selected.sha256,
                  "native_work_submitted": False, "backend_connected": False,
                  "generated": generated, "static_capabilities": capabilities,
                  "selected_catalog": list(catalog.list()), "catalog_get": catalog.get("synthetic"),
                  "deny_default_catalog": list(TemplateCatalog(catalog_file).list())}
        print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
