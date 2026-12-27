# How to maintain a workflow guide

[AI-generated text](#ai-generation-details) · Documentation 1.3.0 · Project direction by Gunwoo Park

Choose a real reader question. Name the responsible source, what can happen, what blocks it and how to recover. A short answer, a numbered example or a table is usually sufficient. Draw the relationship only when the picture makes a difficult choice, interaction or state transition easier to follow. Readers should be able to act on the text alone.

| Reader need | First choice | Check |
|---|---|---|
| Run a command | Short example in `SCRIPTS.md` | Inputs, expected effect and a common refusal |
| Compare conditions | A small table or short answers in `WORKFLOWS.md` | Owner, scope limit and the next step |
| Understand a hierarchy | Indented text or a directory tree | Readability in a terminal and a source viewer |
| Trace competing branches or responsibility | One drawing if the simpler forms still leave ambiguity | Legible labels and a complete text alternative |

The [contract](../docs/CONTRACT.org#workflow-figures) describes the checked records. Preserve scientific figures, dated records and third-party material under their own rules. A usable guide may have no drawings.

## Check one guide

Start in the parent directory of the reviewed sibling collections with Python 3.11 or later on Linux and a trusted local `wb-ontology` 0.1.1. A standalone Documentation export can supply the tools. For the check, point them at a complete collection.

```sh
python3 -IB wb-templates/documentation/diagrams/build.py wb-plugins \
  --ontology wb-plugins/wb-ontology
```

Read `questions`, `components`, `diagrams` and the guide digest separately. The following counts identify these catalogs. They set no target for drawings.

| Collection | Development questions and components | Portable questions and components |
|---|---|---|
| Plugins | 42 and 22 | 40 and 20 |
| Templates | 21 and 17 | 19 and 15 |
| Applications | 20 and 10 | 13 and 3 |

The ten Security questions count once in Plugins. In the portable Applications catalog, verify the Client, Notebook candidate and kit guide as separate groups. A registered question checks the source and routing rules. A site still verifies permissions and actual behavior.

## Follow one decision back to its source

In Plugins, compare `mcp-admission.review` with `wb-security-intake/SECURITY.md`. The gate `mcp-admission.valid` reaches `mcp-admission.no` on failure and `mcp-admission.name` on success. Invalid input stops before Profile selection. A table explains the possible dispositions. A separate release diagram shows the independent decisions to dispatch, read and send.

1. Edit `diagrams/records.json` with its source owner. Preserve each collection and sheet ID, question, entry, owner, edition and scope limit. Check the [template](template.json) for the typed vocabulary. Keep distinct Studio application and template editions.
2. Use `wb-workflows@2`. Each row of `tables.sheets` has `display` set to `text`, `guide` or `entry`. A simple fact in text may use one cited record, result or stop as the question basis. A procedure retains all directed links, including every refusal. An edge under `fails` has role `restriction`. Other edges use `basis`. Every gate needs both outcomes and each route needs an exit. Unavailable evidence stops generation.
3. Choose `text` for a short answer. For a useful drawing pick one place. With `guide` the builder writes the drawing in the collection guide. With `entry` put a marker in the component Markdown entry or its separate Security section. Use two lines, replacing `example` with the sheet ID.

```text
<!-- wb:diagram example -->
<!-- /wb:diagram -->
```

Keep captions short, unique and inert. The selected `.mmd` and its one Markdown fence must agree byte for byte. Keep the owner link, limits, credit and recovery outside the fence. Link to the answer from other pages. When changing a placement, review its consumers, remove just the old marker and fence, update links and verify the new view before retiring an unused file. Keep historical editions with their original template.

## Prepare a new candidate

The builder preserves text around a named fence. It generates the entire collection `WORKFLOWS.md`. Never point it at an existing directory. Review the printed location and compare the files before integrating anything.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  python3 -IB wb-templates/documentation/diagrams/build.py wb-plugins \
    --ontology wb-plugins/wb-ontology --output "$out/candidate"
  printf '%s\n' "$out/candidate"
  diff -u wb-plugins/WORKFLOWS.md "$out/candidate/WORKFLOWS.md"
)
```

An empty diff and exit 0 mean the two guides agree. Exit 1 from `diff` displays changes for review. A failed build can leave partial files. Use a new destination after correcting the source. Check the component pages and any selected `.mmd` files as well. This candidate contains the projected files only. It cannot replace a complete collection. Once integrated, run the ordinary check again and rebuild the offline page.

## Produce a continuous local page

This optional step assumes Node.js with an operator-selected `playwright-core` package, a working headless Chromium, Pandoc, and, only for pages with drawings, a reviewed local browser build of Mermaid. Set `CHROMIUM`, `PANDOC` and `MERMAID_JS` to physical file paths, with no symlink or parent traversal. For Quarto 1.8.26 the standalone Mermaid bundle is under `share/formats/html/mermaid/mermaid.min.js`. Supply an approved local module directory via `NODE_PATH` if needed. No package is downloaded by the command.

```sh
(
  set -eu
  umask 077
  out=$(mktemp -d)
  make_wb_reader() {
    destination=$1
    shift
    node wb-templates/documentation/diagrams/render.cjs wb-plugins \
      --ontology wb-plugins/wb-ontology --chromium "$CHROMIUM" \
      --mermaid "$MERMAID_JS" --pandoc "$PANDOC" --output "$out/$destination" "$@"
  }
  printf '%s\n' "$out"
  make_wb_reader SECURITY.html --security
  make_wb_reader WORKFLOWS.html
)
```

To render Templates or Applications replace the collection argument after `render.cjs`, omit the security invocation and use a fresh output. For a text-only guide such as Templates, omit `--mermaid` and its argument. Only Plugins has the `--security` supplement. The renderer runs the Markdown check first, draws with local Mermaid, compares visible labels and edge counts and writes a script-free HTML file. Relative links assume the final location beside the Markdown file. Compare the HTML `source-sha256` value with the current Markdown. Read the opening choice, a refusal, a recovery and the source link. For Security check the table, condition, refusal and release diagram in the separate guide. A GitHub preview remains a separate observation.

## Change and recovery checks

```sh
python3 -IB wb-templates/documentation/diagrams/test_diagrams.py wb-templates \
  --ontology wb-plugins/wb-ontology
```

The tests use disposable records. They cover a text-only guide, one cited fact, a mixed guide and entry, a successful round trip, missing refusal, unavailable evidence, wrong edition, changed copy, unsafe label, linked input and existing or nested output. If a reader sees a wrong branch, preserve the current records, check the owning procedure and withhold the affected illustration until corrected. Run on a trusted, stable source with a private temporary directory. The explicit local Python package, JavaScript, browser and converter are executable dependencies. A structural check cannot make untrusted tools, changed procedures or a shared writable build area safe.

## Author and project information

Gunwoo Park is the author and Project Director of [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench). The component owner decides the meaning and limits of each claim.

## AI generation details

OpenAI Codex (GPT-6) assisted in developing this guide, source projection and local examples under the Project Director's guidance.

## Software citations and license records

| Material | Use and notice |
|---|---|
| Documentation 1.3.0 and wb-ontology 0.1.1 | Gunwoo Park. Maintain the [template license](../LICENSE) and separate ontology notices. |
| CPython 3.13.5 and shell utilities | Project and compare local sources. Keep PSF and utility notices if redistributing the tools. |
| Quarto 1.8.26, Mermaid 11.6.0 and Pandoc 3.6.3 | Local layout, drawing and Markdown conversion. Preserve applicable GPL and Mermaid MIT notices with redistributed software. |
| Node.js 24.22.2, Playwright Core 1.65.0 and Chromium 156.0.8078.79 | Produce and inspect static SVG. Retain Node MIT, Playwright Apache 2.0 and Chromium BSD and third-party notices if redistributing these tools. |
