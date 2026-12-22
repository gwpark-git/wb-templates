# How to change a decision diagram

[AI-generated text](#ai-generation-details) · Documentation 1.1.0 · Project direction by Gunwoo Park

Start with a question a reader might actually ask. In an incoming MCP workflow, what happens when authentication fails? Read the [documentation contract](../docs/CONTRACT.org) and the component's own procedure. Each drawing is a view of named decisions. A link in the drawing cannot open a study, authorize work or release a result.

| If you want to | Use | Keep in mind |
|---|---|---|
| Read a decision | The collection's `WORKFLOWS.html` or `WORKFLOWS.md` | The offline reader embeds static SVG. GitHub renders the code fence. |
| Copy one drawing | The `.mmd` linked below it | Keep the surrounding purpose, scope limit and owner reference. |
| Correct a condition | The selected collection's `diagrams/records.json` | Review the condition with its owner before changing the graph. |
| Change the drawing rules | [template.json](template.json) and [build.py](build.py) | Check the effects on all three collections. |
| Change the reading layout | [render.cjs](render.cjs) | Rebuild the static pages after checking their Markdown inputs. |

## Check one guide

Use the directory containing the three sibling collections from either the portable set or the development checkout, Python 3.11 or later on Linux and a separately reviewed local `wb-ontology` 0.1.0. Copy a complete shell block. The ordinary reader and the documented applications do not import these tools. A standalone template export can carry these instructions without including a development collection.

```sh
python3 -IB wb-templates/documentation/diagrams/build.py wb-plugins \
  --ontology wb-plugins/wb-ontology
```

The result gives the checked file count and the workflow guide's SHA-256. For the development catalogs expect 42 drawings and 22 components for Plugins, 21 and 17 for Templates, 20 and 10 for Applications. For the 22 December portable selection compare 40 drawings and 20 components for Plugins, 19 and 15 for Templates, 13 and 3 for Applications. Each pair includes the collection overview in the drawing count. Check each group, including Notebook under `local_candidates` in the [portable Applications contract](../docs/CONTRACT.org). The public collection carries those diagrams alongside its independently verified components. Run the same command with the desired collection. The Plugins total already includes ten drawings reused in the security guide. No check inventories the whole disk or verifies prose against live access.

## Follow one decision back to its source

From `wb-plugins` use the sheet `mcp-admission`, its decision `mcp-admission.review` and its `wb-security-intake/SECURITY.md` reference. `mcp-admission.valid` has one `fails` edge to `mcp-admission.no` and one `passes` edge to `mcp-admission.name`. Failure ends the route before Profile selection. The successful path still requires an appropriate assignment. Compare this with the printed example in the Plugins command guide.

1. Select the catalog member, edition and entry. Identify a diagram by the pair of collection and sheet ID. Studio has separate template and application editions. The application entry stays in its collection, away from the Studio compatibility link.
2. Maintain the scope's purpose and limit. Use a short question and one first item. The `items` define actors, records, choices, gates, actions, results and stops. A `gate` needs both outcomes. A `choice` names each route. Every reachable branch must have a way out.
3. Maintain the typed `links`, `tables.captions` and the question's `uses`. Reference each directed step once and treat each `fails` edge as a restriction. Check the source, revision and owner on each row. Use a dated documentary edition for unversioned components. The reader also compares versioned sheets with catalog versions, including both plugin manifests. Source presence and version agreement still require a human review of the meaning.
4. Select only admitted local sources. A withdrawn or unavailable basis stops generation. For a new component, add a placement to its English Markdown entry. Use the same ID as the catalog. For a component maintained in Org, link to the adjacent `WORKFLOW.md`. A blank placement looks like this, on two separate lines.

```text
<!-- wb:diagram example -->
<!-- /wb:diagram -->
```

The resulting `mermaid` fence contains a verbatim copy of the standalone file, including its final newline. GitHub's [diagram documentation](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams) explains its renderer. Use short labels and explicit text for every decision. Keep explanations, links and notices outside the drawing. No HTML, events, external assets or runtime settings belong in labels.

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

An empty diff and exit 0 mean the two guides agree. Exit 1 from `diff` displays changes for review. A failed build can leave partial files. Use a new destination after correcting the source. Check the component pages and their `.mmd` files as well. This candidate contains the projected files only. It cannot replace a complete collection. Once integrated, run the ordinary check again and rebuild the offline page.

## Produce a continuous local page

This optional step assumes Node.js with an operator-selected `playwright-core` package, a working headless Chromium, Pandoc, and a reviewed local browser build of Mermaid. Set `CHROMIUM`, `PANDOC` and `MERMAID_JS` to physical file paths, with no symlink or parent traversal. For Quarto 1.8.26 the standalone Mermaid bundle is under `share/formats/html/mermaid/mermaid.min.js`. Supply an approved local module directory via `NODE_PATH` if needed. No package is downloaded by the command.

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

To render Templates or Applications replace the collection argument after `render.cjs`, omit the security invocation and use a fresh output. Only Plugins has the `--security` supplement. The renderer runs the Markdown check first, draws with local Mermaid, compares visible labels and edge counts and writes a script-free HTML file. Relative links assume the final location beside the Markdown file. Compare the HTML `source-sha256` value with the current Markdown. Read the opening choice, a refusal, a recovery and the source link. Keep the two security copies in agreement. A GitHub preview remains a separate observation.

## Change and recovery checks

```sh
python3 -IB wb-templates/documentation/diagrams/test_diagrams.py wb-templates \
  --ontology wb-plugins/wb-ontology
```

The tests use two disposable sheets. They check a successful round trip, missing refusal, unavailable evidence, wrong edition, changed copy, unsafe label, linked input and existing or nested output. If a reader sees a wrong branch, preserve the current records, check the owning procedure and withhold the affected illustration until corrected. Run on a trusted, stable source with a private temporary directory. The explicit local Python package, JavaScript, browser and converter are executable dependencies. A structural check cannot make untrusted tools, changed procedures or a shared writable build area safe.

## Author and project information

Gunwoo Park is the author and Project Director of [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench). The component owner decides the meaning and limits of each claim.

## AI generation details

OpenAI Codex (GPT-6) assisted in developing this guide, source projection and local examples under the Project Director's guidance.

## Software citations and license records

| Material | Use and notice |
|---|---|
| Documentation 1.1.0 and wb-ontology 0.1.0 | Gunwoo Park. Maintain the [template license](../LICENSE) and separate ontology notices. |
| CPython 3.13.5 and shell utilities | Project and compare local sources. Keep PSF and utility notices if redistributing the tools. |
| Quarto 1.8.26, Mermaid 11.6.0 and Pandoc 3.6.3 | Local layout, drawing and Markdown conversion. Preserve applicable GPL and Mermaid MIT notices with redistributed software. |
| Node.js 24.22.2, Playwright Core 1.65.0 and Chromium 156.0.8078.79 | Produce and inspect static SVG. Retain Node MIT, Playwright Apache 2.0 and Chromium BSD and third-party notices if redistributing these tools. |
