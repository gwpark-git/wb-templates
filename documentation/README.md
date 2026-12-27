# wb-templates documentation

[AI-generated text](#ai-assistance)

**Documentation 1.3.0 · Project direction by Gunwoo Park**

A standalone copy contains the local catalog, planner, examples and [license](LICENSE). Use the discovery command below from the copied directory. For other collections, the handbook, worked scientific examples and links beginning with `../`, open this folder inside the complete wb-templates collection. The planner works without those siblings. Rebuilding the full site requires the collection and its separate tools.

## Use a document structure

Use `python3 -B -m wb_documentation discover` from this directory with Python 3.11 or later. Look for version 1.3.0. Choose one of thirteen structures. [List structures and plan a small site (full collection)](../SCRIPTS.md#document-planning) before selecting a renderer. Planning leaves your document and your application untouched. A complete copy includes the [license](LICENSE), [catalog](catalog.json), schemas, tests and [workflow tools](diagrams/README.md).

Read [the contract](docs/CONTRACT.org), [verification boundaries](docs/VERIFICATION.org) and [the catalog](catalog.json). Each `templates/<id>/template.json` shares [common definitions](definitions/common.json) and provides a `starter.md`. For application functions and contextual help, also read [feature-help pairing and coverage](docs/FEATURE_HELP.org). It separates short code/layout guidance, a documentation summary and detailed source procedures; its illustrative metadata adds no task-schema field or resolver. [Check a changed condition](examples/feature-impact/README.org) by hand or with an optional feature comparison. The existing document-plan command keeps its own inputs and output. The structures cover user guides, tutorials, how-to, technical reference, architecture, application manuals, Python package guides, release notes, websites, Reveal.js, PPTX, verification specifications and verification reports.

For an analysis, start with the [compact software citation and license style](examples/quarto-comparison/README.md#software-citations-and-license-records). It shows how to connect an actual revision to its use, attribution and notices in a closing table.

Include the [verification list](docs/VERIFICATION.org#verification-list) in the reader's edition. The [specification](templates/verification-spec/starter.md) and [report](templates/verification-report/starter.md) keep the same IDs from focused development checks to a combined stable recheck. A shared run can support multiple observations. Give every item its own outcome and limit.

## Check paragraph breaks

Use one physical line for each ordinary paragraph of an AI reply or document. Do not start a new source line at each sentence or fixed column. Leave a blank line between paragraphs. The editor or browser wraps the text to the available width. Preserve structural lines, quotations, source code and deliberate breaks.

From the `documentation` directory, try a deliberately split paragraph. This optional Python 3.11+ check reads standard input and reports line ranges without rewriting the guide.

```sh
printf 'Choose the saved answer.\nOpen it in the reader.\n' |
  python3 -IB wb_documentation/paragraphs.py --format md
```

Expect exit 3 and the range `[1, 2]`. Replace the first `\n` with a space and keep the last `\n`. Both sentences now share one source line and the check returns 0. For an Org file, use `python3 -IB wb_documentation/paragraphs.py --format org < guide.org`. Exit 2 means the input or arguments could not be checked. See the [limits](docs/CONTRACT.org#paragraphs) and [verification list](docs/VERIFICATION.org#paragraph-check).

## Choose a documentation family

| Family | Use it for | Worked preset |
| --- | --- | --- |
| Basic documentation (`basic`) | Project and research documentation, procedures, results and presentations | [Quarto comparison](examples/quarto-comparison/README.md) |
| Python package guide (`python-package`) | Installation, first successful run, API and troubleshooting for a Python package | [Read a retained Workbench request with wb-python](examples/python-package/README.md) |

The [catalog](catalog.json) assigns each structure to a family. `discover` shows those family IDs, and `plan` selects an individual template such as `user-guide` or `python-package-guide`. Use a family for the reader's purpose and choose the output separately.

The basic preset combines Markdown chapters into a continuous report and a Reveal.js deck with a physical-quantity comparison, linked data and a source diff. The Python preset pairs its [starter](templates/python-package-guide/starter.md) with the wb-python reader layout, including a hierarchical outline, copy buttons and an Edit route. Both examples have direct render commands. The catalog CLI supplies plan/build support. To reproduce the Python example's exact visual layout, use its dedicated render command.

See the [worked examples](#documentation-families) in this copy. A standalone copy can render both examples with the accompanying commands.

The [scientific-publishing template (full collection)](../scientific-publishing/README.md) provides Org-first rendering and [format presets (full collection)](../scientific-publishing/presets/README.md).

Use the [scientific profile review guide](docs/SCIENTIFIC_PROFILES.md) to document interactive views of stored quantities and to select the mBLA or BD–MC analysis route.

```sh
PYTHONPATH=/path/documentation python3 -m wb_documentation discover
PYTHONPATH=/path/documentation python3 -m wb_documentation plan --task task.json
PYTHONPATH=/path/documentation python3 -m wb_documentation build \
  --task task.json --publisher-root /path/scientific-publishing \
  --quarto /path/quarto --output /separate/new-build
PYTHONPATH=/path/documentation python3 -m wb_documentation review \
  --task task.json --package /separate/new-build --output /separate/review.json
PYTHONPATH=/path/documentation python3 -m wb_documentation impact \
  --task task.json --baseline /previous/documentation-plan.json
```

The task's `mode` defaults to `documentation-only`. `evidence-review` reviews existing source-version evidence. `executable-verification` requires a separate explicit authorization and a caller-owned fixed recipe; this engine never starts application tests. Modes grant no execution, privilege, release or scientific authority. Publication QA checks generated documents independently of claim evidence. Static plan/review never invoke a subprocess.

Website adaptation assembles the publisher's generated QMD fragments into one page per explicit source and supplies a searchable hierarchical sidebar, right “On this page” navigation, code copying, native math/images, source links and document version. Source content cannot supply Quarto execution/configuration. Same-origin search JSON is enabled only for the generated, separately served static documentation site; this adapter changes no application API permissions. Reveal.js/PPTX default to a paired output request; each render attempt survives later failure. The optional [presentation layout](presentation/README.md) offers additional editable PowerPoint and browser presentation design.

Copy this child with its license and guides. Document builds additionally need the separately copied scientific-publishing child and an explicitly selected Quarto. No original-workspace path, private Profile, transcript or dataset is needed. Generated products and application evidence stay outside this source. MIT covers the first-party tools. Keep each example’s terms and notices. Dependencies and supplied content retain their own terms.

Project direction: Gunwoo Park. Local preparation does not claim publication, scientific validation or universal input isolation.

## From the question to the reading

[Choose a task in this edition](changes-0.8.0.md). Start with an [Org calibration note (full collection)](../research-ui/examples/org-workspace/README.md), [a saved Jupyter example (full collection)](../scientific-publishing/docs/NOTEBOOK.org) or [a background calculation (full collection)](../agent-interface/README.md). These examples use synthetic inputs. The Jupyter application is a separate distribution.

The [worked methods (full collection)](../methods/README.md) include finding a missing objection, checking the edition behind a link, recovering an interrupted reply and deciding which part of a study needs another review.

## An introduction to ontology

Can a record with no arrows on a map affect four decisions? Start with the [interactive worksheet (full collection)](../methods/ontology-decisions/views/report.html) or the [short slides (full collection)](../methods/ontology-decisions/views/slides.html). [Follow the example by hand (full collection)](../methods/ontology-decisions/README.md), [choose a Template (full collection)](../ontology/README.md) or [compare the releases](changes-0.7.0.md).

## Collection guide

- [Purpose, setup and worked scientific examples](collection-guide/_guide.md)
- [Functional reference for code, configuration, data and checks](collection-guide/_reference.md)
- [Template catalog (full collection)](../README.md#templates) and [copying contract (full collection)](../PACKAGING.org)
- [Validation and reproduction notes (full collection)](../provenance/VALIDATION.org)

- [Changes in the 0.6.1 documentation and comparison kit](changes-0.6.1.md)
- [Changes in the 0.6.0 collection](changes-0.6.0.md)
- [Which actions work offline or require an owner?](wb-python-preset.md)
- [Generate a synthetic workspace (full collection)](../wb-studio/README.md)
- [Three questions about one measurement (full collection)](../examples/affiliated-agents/README.md)

## Scientific templates

- [mBLA modernization (full collection)](../wb-mbla/README.md), [inlet velocity validation (full collection)](../wb-mbla/docs/INLET_VELOCITY.org), [profile guide (full collection)](../wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md), and the [interactive regression and site examples (full collection)](../wb-mbla/modern-lv2/tools/profile-explorer.html)
- [BD–MC modernization (full collection)](../wb-bd-mc/docs/MODERNIZATION_LEVELS.org), [build and use (full collection)](../wb-bd-mc/docs/BUILD_AND_USAGE.md), and the [Carnahan–Starling pressure comparison (full collection)](../examples/bdmc-eos/README.md)
- [Plot styles (full collection)](../plot-styles/README.md), [wb-style (full collection)](../wb-style/README.md), and [scientific CSV I/O (full collection)](../scientific-io/README.md)
- [wb-python reader guide and API reference (full collection)](../wb-python/README.md)

## Documentation families

| Family | Read or copy | Bundled browser example |
| --- | --- | --- |
| Basic documentation | [Quarto report and slide project](examples/quarto-comparison/README.md), [guide chapter](examples/quarto-comparison/_guide.md), [methods](examples/quarto-comparison/_methods.md), [results](examples/quarto-comparison/_results.md), [source comparison](examples/quarto-comparison/_code.md) | [HTML report](examples/quarto-comparison/report.html), [Reveal.js slides](examples/quarto-comparison/slides.html), [PDF slides](examples/quarto-comparison/slides.pdf) |
| Python package guide | [Worked request-readback guide](examples/python-package/guide.md), [render instructions](examples/python-package/README.md) | [Formatted Python guide](examples/python-package/preview.html) |

The Quarto comparison report and deck were refreshed on 12 December. The Python package preview remains a historical formatting example. For the current SDK use its [installation and receipt guide](wb-python-preset.md). To follow the current collection, use the Markdown and Org links above.

## Build and read the HTML edition

Follow the [README build command (full collection)](../README.md#build-the-html-site) to render the selected documentation with Quarto. Open the generated site from its output directory so relative links to PDF, CSV and source files resolve. **Source** opens the maintained Markdown or Org file. **Edit** in a formatted report, Python guide or slide deck opens the editing instructions within that document.

[Author and project information](#author-and-project-information)

## Which example belongs in a manual?

Start with a user action and the result they should recognize. Pick a structure from the catalog, keep its version and identify a source for the claim. Use a short example with its prerequisites and side effects.

If a command can change data, show its boundary before the example. Keep the approved source, expected observation and an explanation of how to recover from a typical error.

[Guide provenance](#ai-assistance)

## Author and project information

Gunwoo Park originated and directs [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench). The first-party tools use the [local grant](LICENSE). Preserve the [presentation notice](presentation/NOTICE.org) and [renderer and font credits](examples/quarto-comparison/THIRD_PARTY_NOTICES.md).

## AI assistance

OpenAI Codex (GPT-6) assisted with the English instructions, decision records, practical examples and checks for this edition. The examples, scientific sources and renderer assets retain their own attribution.
