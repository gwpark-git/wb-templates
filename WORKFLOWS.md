# What can I reuse?

[AI-generated text](#ai-generation-details)

wb-templates · Guide 2.0.0 · 26 December 2026 · Project direction by Gunwoo Park

Choose a saved result, an offline example or an interface for a new calculation. Check which assumptions and source records must travel with the output.

[Collection](README.md) · [Terminal examples](SCRIPTS.md) · [Offline guide](WORKFLOWS.html) · [Edit this guide](#edit-this-guide)

## Find a decision

**Selecting a method**

- [Where should I start?](#where-should-i-start)
- [Can a selected passage leave its source?](#can-a-selected-passage-leave-its-source)
- [How do I turn a source into a guide?](#how-do-i-turn-a-source-into-a-guide)
- [Where does a diagram come from?](#where-does-a-diagram-come-from)

**Writing and reading**

- [Which example belongs in a manual?](#which-example-belongs-in-a-manual)
- [How can I check the report and slides together?](#how-can-i-check-the-report-and-slides-together)
- [Can I reuse an existing definition?](#can-i-reuse-an-existing-definition)
- [Can I edit what I am reading?](#can-i-edit-what-i-am-reading)
- [Which source owns the published claim?](#which-source-owns-the-published-claim)

**Interfaces and workspaces**

- [Which Python interface do I need?](#which-python-interface-do-i-need)
- [What runs when I submit a task?](#what-runs-when-i-submit-a-task)
- [How do I start with the Studio workspace template?](#how-do-i-start-with-the-studio-workspace-template)

**Tables and figures**

- [How do I read a data column?](#how-do-i-read-a-data-column)
- [How do I prepare a monochrome figure?](#how-do-i-prepare-a-monochrome-figure)
- [How can I reuse the paper style?](#how-can-i-reuse-the-paper-style)

**Scientific model boundaries**

- [Which BD-MC result can I compare?](#which-bd-mc-result-can-i-compare)
- [Which mBLA level should I open?](#which-mbla-level-should-i-open)
- [How do I check a baseline replay?](#how-do-i-check-a-baseline-replay)
- [Where do I inspect an iteration?](#where-do-i-inspect-an-iteration)

Check the purpose, limit and owner before acting. Only the responsible person or service can authorize the action.

## Where should I start?

**wb-templates** · 2026-12-27

To check a number, start with the saved table and its units. To learn a method, use the named synthetic example. To begin a study, choose the scientific scope and inputs first.

Copy the complete child with its guide and notices. Keep output in a separate directory. A saved result shows what was recorded for one case. A fresh calculation has its own cost and authority.

[Owner guide](PACKAGING.org) · [All decisions](#find-a-decision)

## Can a selected passage leave its source?

**wb-templates** · 2026-12-27

The reader keeps the selected source range and its edition. A consuming application checks the authenticated reader, retrieves permitted material and previews the destination before any separate transmission.

A visible selection alone gives no authority to save, run code or contact a model. After an edit, resolve the passage against the current source and confirm any changed content.

[Owner guide](research-ui/docs/CONTRACT.org) · [All decisions](#find-a-decision)

## How do I turn a source into a guide?

**wb-templates** · 2026-12-27

Choose the reader and the question, then select a documentation family. Register the source and its edition. Write a usable example and state which claims come from inspection, saved evidence or a permitted run.

Read the continuous page beside the original. Check the first useful result and one recovery path. A request to document a program does not authorize running it.

[Owner guide](documentation/docs/CONTRACT.org) · [All decisions](#find-a-decision)

## Where does a diagram come from?

**wb-templates** · 2026-12-27

Each sheet identifies a question, component, guide, edition, starting record and display choice. A single fact needs a cited source. Directed steps preserve the permitted and refused routes at each gate.

Correct the rule with its owner first. Rebuild the guide and any selected Mermaid file from the records. Check the one placement against its source. Local rendering leaves the GitHub renderer untested.

[Owner guide](documentation/docs/CONTRACT.org) · [All decisions](#find-a-decision)

## Which example belongs in a manual?

**documentation** · 1.3.0

Start with a user action and the result they should recognize. Pick a structure from the catalog, keep its version and identify a source for the claim. Use a short example with its prerequisites and side effects.

If a command can change data, show its boundary before the example. Keep the approved source, expected observation and an explanation of how to recover from a typical error.

[Owner guide](documentation/docs/CONTRACT.org) · [All decisions](#find-a-decision)

## How can I check the report and slides together?

**documentation-quarto** · 2026-12-12

Copy the comparison example with its data and notices. Make a change in the copy and render to a fresh directory. Compare one value in both outputs with the supplied CSV.

Keep the local assets and notices together. These synthetic examples teach report preparation. A successful build alone cannot verify a scientific result.

[Owner guide](documentation/examples/quarto-comparison/README.md) · [All decisions](#find-a-decision)

## Can I reuse an existing definition?

**ontology** · 1.0.0

Try one real question against a small reviewed record. Select a compatible definition only if the kinds, directed statements and evidence roles preserve the meaning of that question.

Keep separate vocabularies when necessary. A comparison between scopes needs an explicit basis and direction. Review any inference with the source owner.

[Owner guide](ontology/ADOPTION.org) · [All decisions](#find-a-decision)

## Can I edit what I am reading?

**research-ui** · 0.2.6

The inert reader keeps the original Org text and maps a selection to its source. For an edit, the consuming application must supply a permitted write operation with the expected version.

If the revision changed, keep the proposed text and resolve the conflict. Images use a permitted application resolver. Viewing a code block never executes it.

[Owner guide](research-ui/docs/CONTRACT.org) · [All decisions](#find-a-decision)

## Which source owns the published claim?

**scientific-publishing** · 0.4.0

Keep the knowledge in the original document. Use an Org plan to select approved passages and specify the desired output. Review the intermediate Quarto source before rendering.

Keep code inert and generated files separate. A local page or a slide deck is a review artifact. Its owner decides whether and where it may be published.

[Owner guide](scientific-publishing/docs/ARCHITECTURE.org) · [All decisions](#find-a-decision)

## Which Python interface do I need?

**wb-python** · 0.10.2

Use the base SDK to validate a request offline. For work in a Profile, choose its existing owner and a compatible runtime. For managed studies, use an enrolled service and the actual assignment.

The SDK consumes existing authority. A local validation leaves all services idle. For an uncertain submission preserve the original operation and inspect its status before acting again.

[Owner guide](wb-python/docs/API.org) · [All decisions](#find-a-decision)

## What runs when I submit a task?

**agent-interface** · 0.2.0

The client submits a bounded operation, parameters and selected references. A fixed worker handles a validated task. The client can inspect progress and retrieve the recorded result or artifact.

Returned code is text. A request cannot choose arbitrary Python, shell commands or paths. A worker under the same account has no independent isolation guarantee.

[Owner guide](agent-interface/docs/ARCHITECTURE.org) · [All decisions](#find-a-decision)

## How do I start with the Studio workspace template?

**wb-studio** · 0.4.1

Choose a declarative workspace template. Prepare a new directory and synthetic inputs. Inspect the configuration before opening it with a separately selected Studio application.

This package supplies only the workspace generator. The kit creates the starting files. The application owns the live workspace. Existing destinations and links that escape the approved path must be rejected.

[Owner guide](wb-studio/docs/CONTRACT.org) · [All decisions](#find-a-decision)

## How do I read a data column?

**scientific-io** · 0.1.1

Inspect the actual header before choosing numeric columns. Keep the original values and the declared units. When an archive has a documented schema, use its specific reader and preserve its conventions.

Only the generic CSV tools are included. The generic CSV reader cannot infer a physical unit or repair a legacy convention. Check the first selected rows against the source before applying a scientific transformation.

[Owner guide](scientific-io/docs/CSV.org) · [All decisions](#find-a-decision)

## How do I prepare a monochrome figure?

**plot-styles** · 0.2.1

Begin with a checked data mapping. Choose the personal style and its color or monochrome mode. Keep the same quantities and units in both outputs.

Inspect line distinctions, tick labels and legend at the final size. A change of appearance cannot verify a scientific result.

[Owner guide](plot-styles/docs/DEVELOPER.org) · [All decisions](#find-a-decision)

## How can I reuse the paper style?

**wb-style** · 0.2.0

Use the researcher-derived style settings with neutral data first. Check the axes, spines, type and ticks. Then supply values and labels from the new research task.

This edition contains plotting support only. Keep the original style attribution and applicable notices. The appearance settings contain no authorization to distribute the paper or reuse its data.

[Owner guide](wb-style/docs/STYLE_AND_VALIDATION.org) · [All decisions](#find-a-decision)

## Which BD-MC result can I compare?

**bd-mc** · 0.1.0

Select the model and observable before comparing runs. The portable baseline, modern component tests and equilibrium exchange use different references. For equilibrium pressure, pair the saved observations with their sampling conditions.

An MC sweep counts attempts. It supplies no physical transport time. Equilibrium agreement cannot establish the behavior of the active shear controller.

[Owner guide](wb-bd-mc/docs/MODERNIZATION_LEVELS.org) · [All decisions](#find-a-decision)

## Which mBLA level should I open?

**mbla-cpp** · published-parent-a49049c

Choose Level 1 to reproduce the portable baseline, Level 2 to inspect the solver organization or Level 3 to connect a transport provider through the Level 2 case driver.

This example uses the published parent a49049c. Use the evidence for the selected numerical convention and physical regime. A comparison in a local equilibrium example cannot validate a new transport law or a cake regime.

[Owner guide](wb-mbla/README.md) · [All decisions](#find-a-decision)

## How do I check a baseline replay?

**mbla-cpp-modern-lv1** · published-parent-a49049c

Use the declared build and frozen case. Use inlet_velocity_order set to 1 for historical replay and check the saved observables. Compare the output under the declared tolerances.

Keep the comparison fixtures unchanged. Later numerical corrections require a separate comparison against their own stated reference.

[Owner guide](wb-mbla/modern-lv1/docs/VALIDATION.org) · [All decisions](#find-a-decision)

## Where do I inspect an iteration?

**mbla-cpp-modern-lv2** · published-parent-a49049c

Follow the validated case through the hydraulic solve and transverse calculations. Inspect the wall update and applicable cake search before reading the convergence and analysis outputs.

Use the current Level 2 validation record for the inlet reconstruction. Check the optional Python kernel against its own evidence. Do not mix outputs from differing conventions.

[Owner guide](wb-mbla/modern-lv2/docs/LEVEL_2.org) · [All decisions](#find-a-decision)

## Edit this guide

Find the question and its source edition in the [operational records](diagrams/records.json). Correct the rule with the owner. Use text unless a diagram makes a difficult decision easier. Rebuild with the documentation template and the reviewed wb-ontology reader. Compare the candidate with the source and inspect the offline page before replacing a copy.

## Author and project information

Gunwoo Park is the author and Project Director of [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench).

## AI generation details

OpenAI Codex (GPT-6) assisted with the English explanations and local checks. A site must verify its own configuration and permissions.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| **wb documentation and wb-ontology** | Gunwoo Park. The documentation template 1.3.0 projects operational records checked with wb-ontology 0.1.1. Retain the [project license](LICENSE) and separate component notices. |
| **Local tools** | CPython 3.13.5 checked the records. Pandoc 3.6.3 converted Markdown. Keep the PSF and GPL notices respectively with any redistributed tools. |
| **Offline reader** | Node.js 24.22.2 and Playwright Core 1.65.0 drove Chromium 156.0.8078.79 to prepare the local page. Retain the Node MIT, Playwright Apache 2.0 and Chromium BSD and third-party notices if redistributing the tools. |
