# wb scientific I/O — CSV

[AI-generated text](#diagram-credit) · Project direction by **Gunwoo Park**

Inspect a CSV header before selecting columns. The reader returns finite
numeric values in the order you specify, with descriptive metadata.

[CSV contract](docs/CSV.org) / [License](LICENSE)

With Python 3.10+ and NumPy 1.24+, install from this folder:

```sh
python3 -m pip install .
```

Use your own file and column names in this example:

```python
from wb_scientific_io.csv_table import inspect_csv, read_csv
info = inspect_csv("measurement.csv")
table = read_csv("measurement.csv", columns=["time", "pressure"])
```

Values remain unchanged, column order is explicit and units are not inferred.
Malformed/ragged headers or selected missing/nonfinite/text values fail with
`FormatError`. Unrelated text columns can remain in the same file. This is an
I/O contract. Use the bundled synthetic cases to check it with
`python3 -B -m unittest discover -s tests -v`.
License text and attribution are retained; no original data/library is bundled.

## How do I read a data column?

Inspect the actual header before choosing numeric columns. Keep the original values and the declared units. When an archive has a documented schema, use its specific reader and preserve its conventions.

<!-- wb:diagram scientific-io -->
```mermaid
flowchart TD
    accTitle: How do I read a data column?
    n_t["Source table"]
    n_h["Inspect headers and declared units"]
    n_ok{"Do selected fields match the schema?"}
    n_stop["Resolve the ambiguous column"]
    n_read["Read the selected numeric values"]
    n_out["Compare sample rows with the source"]
    n_t --> n_h
    n_h --> n_ok
    n_ok -->|No| n_stop
    n_ok -->|Yes| n_read
    n_read --> n_out
```
<!-- /wb:diagram -->

Only the generic CSV tools are included. The generic CSV reader cannot infer a physical unit or repair a legacy convention. Check the first selected rows against the source before applying a scientific transformation.

[Mermaid source](diagrams/scientific-io.mmd)

## Diagram credit

OpenAI Codex (GPT-6) assisted with the English decision guide and drawing on 22 December 2026. Preserve the component license and the notices for any tools you redistribute. GitHub selects its Mermaid renderer.
