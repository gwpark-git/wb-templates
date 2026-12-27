# Scientific publishing template

[AI-generated text](docs/NOTEBOOK.org#generation)

Org-first publication plans, readable QMD, Reveal.js/PPTX slides and static Quarto sites. Original knowledge stays in its source files. The current Workbench agent interprets free-form instructions; deterministic conversion and rendering use explicit, separate stages. No model-provider service is required.

Read the .org guides as plain text in any editor. Asterisks mark headings.

Start with [the user guide](docs/USER_GUIDE.org), [architecture](docs/ARCHITECTURE.org) and [manifest contract](docs/MANIFEST.org). This template supplies [three presets](presets/README.md) and [synthetic demonstrations](examples/README.md). Choose them through wb-plugins Publication Support or use the local CLI. For a saved Jupyter session, [make an offline reading](docs/NOTEBOOK.org). Use `wb-publish notebook` to trace questions, group derivations or move a fitting window in a self-contained HTML file. Select `--mode outline` for a first tree, `--pdf` to print the checked reading using local Chromium and `--multipage` for linked chapters. All three are optional. The [synthetic example](examples/notebook/series.ipynb) needs no Notebook server. For an existing task store, [capture a completed task](docs/INTERACTIVE_HANDOFF.org) to reuse selected figures and native artifacts from Org without rerunning it.

Python 3.11+ and Quarto are required. The runtime Python package uses only the standard library; install this directory with pip, or set PYTHONPATH to it. The CLI is `python -m wb_scientific_publishing` (installed alias: `wb-publish`). Stages are `inspect`, `plan`, `generate`, `render`, `validate`, `package`, and `preview`, plus optional `capture` for an existing wb_interactive task store. The separate `notebook` group provides `extract`, `build` and `check`. It does not introduce a global `wb` command.

```sh
python tests/run.py --quarto /absolute/path/to/quarto \
  --work /separate/test-work --report /separate/test-results.json
```

Tests require the real selected Quarto, exercise its bundled Pandoc and actually render Reveal.js/PPTX/HTML. No unexecuted dependency check counts as a passed render. See [development status](docs/DEVELOPMENT.org) for scope and limitations.

Original documents are read-only; output roots must be separate. Org and notebook code stays inert. Client-side JavaScript is an explicit browser feature with a static PowerPoint alternative. Live computational backends and deployment are separate, unsupported operations. Prepared control manifests are trusted operator records; use the normal Docker/network boundaries for isolation.

This child is independently copyable with its LICENSE, NOTICE, source and guides. Private research sources, environments, generated outputs and personal plotting presets are not bundled. See NOTICE.md before sharing generated packages.

Project direction: Gunwoo Park.

## Which source owns the published claim?

Keep the knowledge in the original document. Use an Org plan to select approved passages and specify the desired output. Review the intermediate Quarto source before rendering.

Keep code inert and generated files separate. A local page or a slide deck is a review artifact. Its owner decides whether and where it may be published.

[Guide provenance](docs/NOTEBOOK.org#generation)
