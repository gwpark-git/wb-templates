# Make and check a document from the terminal

[AI-generated text](#ai-generation-details) · Project direction by Gunwoo Park · Guide 1.1.2 · 27 December 2026

[Collection](README.md) · [Decisions](WORKFLOWS.md) · [Offline commands](SCRIPTS.html)

Choose an output before starting. The first examples list styles and plan a small document. The next ones render a Python guide or inventory saved cells without running them. The last group creates disposable copies and checks which decisions still need a human.

[Document planning](#document-planning) · [Rendered guides and saved cells](#rendered-guides-and-saved-cells) · [Copies and safeguards](#copies-and-safeguards)

Start one directory above `wb-templates`. Use a POSIX shell and Python 3.11 or later on Linux. Read the selected code first. Copy one complete block at a time, including delimiters. Each starts independently. A block that writes files prints a private, new location. Keep it separate from working data. If a directory is unavailable, check your temporary storage and retry with a fresh destination. Avoid reusing a partial output. No sign-in, service, network or live research record is needed.

With the sibling Plugins collection and Active Development 0.4.1, list these tasks with `python3 -IB wb-plugins/wb-active-development/scripts/active_development.py tools --guide wb-templates/SCRIPTS.md --list`. Check the requested output against the selected template and open the resulting document before relying on it.

## Document planning

### List available document structures

Read only. Look for package `1.3.0` and `python-package-guide`. Families describe readers and purposes. Choose the output format separately. The source module commands enter a trusted directory before importing code.

```sh
(
  set -eu
  cd wb-templates/documentation
  python3 -EBs -m wb_documentation discover
)
```

### Plan a one-page site

Write a small Markdown source and a task in a new directory. Inspect `source_pins` and the website structure in `plan.json`. A missing input or unknown template needs a corrected task. No renderer or website starts.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  printf '%s\n' '# Calibration' '' 'The recorded distance is 12 m.' > "$out/index.md"
  cat > "$out/task.json" <<'JSON'
{"schema":"wb.documentation.task.v1","id":"calibration","title":"Calibration",
 "template":"website","template_version":"1.0.0","document_version":"1.0.0",
 "entry":"index.md","sources":["index.md"],"claims":[]}
JSON
  cd wb-templates/documentation
  python3 -EBs -m wb_documentation plan --task "$out/task.json" > "$out/plan.json"
  cat "$out/plan.json"
  printf '%s\n' "$out/plan.json"
)
```

### Check the guide against the catalog

Read only. Requires the sibling `wb-plugins/wb-ontology` package. Expect 15 components and 19 questions and no drawings. If the check names a stale file, use the [workflow procedure](documentation/diagrams/README.md) to prepare a candidate and inspect the difference.

```sh
python3 -IB wb-templates/documentation/diagrams/build.py wb-templates \
  --ontology wb-plugins/wb-ontology
```

## Rendered guides and saved cells

Use a trusted Quarto 1.8.26 on `PATH` for the first example. The last two use a trusted Pandoc 3.6.3 on `PATH`. Both were available in the authoring environment. A missing converter is a local prerequisite. Keep the original in place.

### Read a Python package example as HTML

Copy the training source before rendering. Open `reader.html` and follow the link back to `guide.md`. Both stay in the new directory. The scripts displayed in the guide remain text. If Quarto cannot be found, a previously prepared guide remains readable.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  base=wb-templates/documentation
  cp "$base/examples/python-package/guide.md" "$out/guide.md"
  sh "$base/templates/python-package-guide/render.sh" "$out/guide.md" "$out/reader.html"
  printf '%s\n' "$out/reader.html"
)
```

### Read the instructions of an Org lecture

Read only. Expect `scientific-lecture` and `Graduate students`. Inspection reads the settings. A later production build also needs generated teaching material such as `diffusion.png`. Do not infer that the media or computation was verified.

```sh
(
  set -eu
  cd wb-templates/scientific-publishing
  python3 -EBs -m wb_scientific_publishing inspect \
    --root "$PWD/examples" --source examples/lecture.org
)
```

### Inventory a saved notebook without executing a cell

Extract the five-cell example to a new directory. Open `inventory.json` and `outline.json`. The saved source and outputs can be sensitive. The extraction runs no kernel. On a scope error check both the input root and the path relative to the current directory.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  cd wb-templates/scientific-publishing
  python3 -EBs -m wb_scientific_publishing notebook extract \
    --root "$PWD/examples" --source examples/notebook/series.ipynb --output "$out/notes"
  printf '%s\n' "$out/notes/inventory.json"
)
```

## Copies and safeguards

### Make a clean copy of the documentation template

The local export creates a new directory. Look for the workflow template, builder and catalog. A source copy grants no installation or publication. Keep the separately reviewed ontology reader available when checking collection decisions.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  python3 -IB wb-templates/tools/export_template.py \
    --template documentation --destination "$out/docs"
  test -s "$out/docs/diagrams/template.json"
  test -s "$out/docs/diagrams/build.py"
  printf '%s\n' "$out/docs/catalog.json"
)
```

### Create an empty Studio study area

Write the synthetic workspace to a new child directory. Expect `wb.studio.creation-result.v1` and `application not started`. Review the documents and metadata before opening a separately authorized application. An existing destination is refused.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  python3 -IB wb-templates/wb-studio/create_workspace.py --workspace "$out/study"
)
```

### Confirm that an existing directory is protected

This example creates a private directory with one marker, then asks the generator to use that existing directory. Expect `Creation refused` and generator exit 2. The enclosing block returns 0 only if the marker is unchanged. Choose a new destination for a real project.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  printf '%s\n' 'keep this' > "$out/marker"
  status=0
  python3 -IB wb-templates/wb-studio/create_workspace.py --workspace "$out" || status=$?
  test "$status" -eq 2
  test "$(cat "$out/marker")" = 'keep this'
  printf '%s\n' "Existing marker preserved in $out"
)
```

## Author and project information

Gunwoo Park is the author and Project Director of [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench). See the [workflow guide](WORKFLOWS.md) before adapting an example.

## AI generation details

OpenAI Codex (GPT-6) assisted in drafting and checking the terminal examples. Observations apply to the selected local sources and synthetic inputs. Production destinations and study data have their own permissions.

## Software citations and license records

| Material | Actual use and notice to retain |
|---|---|
| wb Templates | Gunwoo Park. Documentation 1.3.0, Scientific Publishing 0.4.0, Studio generator 0.4.1 and wb-ontology 0.1.1 supply the examples. Keep the [collection license](LICENSE) and separate component notices. |
| CPython 3.13.5 | Reads the examples and their local inputs. Keep the Python Software Foundation license with redistributed software. |
| Pandoc 3.6.3 | Creates this continuous reader. Keep applicable GPL notices with a redistributed renderer. |
| Quarto 1.8.26 and shell utilities | Quarto launches Pandoc for the Python reader. The shell, cp, cat, printf and mktemp make isolated examples. Keep the GPL and applicable utility notices if redistributing the tools. |
