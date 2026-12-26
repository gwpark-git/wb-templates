# What can I reuse?

[AI-generated text](#ai-generation-details)

wb-templates · Guide 1.0.0 · 22 December 2026 · Project direction by Gunwoo Park

Choose a saved result, an offline example or an interface for a new calculation. Check which assumptions and source records must travel with the output.

[Collection](README.md) · [Terminal examples](SCRIPTS.md) · [Offline illustrated guide](WORKFLOWS.html) · [Edit these diagrams](#edit-these-diagrams)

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

Follow the arrow out of each decision. A condition describes the check to make. Only the responsible person or service can authorize the action. Each diagram has a text explanation and a separate Mermaid source.

## Where should I start?

**wb-templates** · 2026-12-22

To check a number, start with the saved table and its units. To learn a method, use the named synthetic example. To begin a study, choose the scientific scope and inputs first.

<!-- wb:diagram choose-input -->
```mermaid
flowchart TD
    accTitle: Where should I start?
    n_u["Researcher"]
    n_need{"What do you need?"}
    n_read["Inspect a saved table and its units"]
    n_demo["Choose a documented example"]
    n_new["Define the model and inputs"]
    n_ok{"Scope and dependencies confirmed?"}
    n_no["Check the method before running"]
    n_copy["Use a detached copy and fresh output"]
    n_u --> n_need
    n_need -->|Read| n_read
    n_need -->|Learn| n_demo
    n_need -->|Calculate| n_new
    n_demo --> n_ok
    n_new --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_copy
```
<!-- /wb:diagram -->

Copy the complete child with its guide and notices. Keep output in a separate directory. A saved result shows what was recorded for one case. A fresh calculation has its own cost and authority.

[Owner guide](PACKAGING.org) · [Mermaid source](diagrams/choose-input.mmd) · [All decisions](#find-a-decision)

## Can a selected passage leave its source?

**wb-templates** · 2026-12-22

The reader keeps the selected source range and its edition. A consuming application checks the authenticated reader, retrieves permitted material and previews the destination before any separate transmission.

<!-- wb:diagram reuse-context -->
```mermaid
flowchart TD
    accTitle: Can a selected passage leave its source?
    n_r["Selected passage and source revision"]
    n_same{"Is the source still current?"}
    n_no["Reopen and select the intended text"]
    n_preview["Review the exact passage and recipient"]
    n_grant{"May the application send it there?"}
    n_stop["Retain the local selection"]
    n_yes["Pass the approved slice to the application"]
    n_r --> n_same
    n_same -->|No| n_no
    n_same -->|Yes| n_preview
    n_preview --> n_grant
    n_grant -->|No| n_stop
    n_grant -->|Yes| n_yes
```
<!-- /wb:diagram -->

A visible selection alone gives no authority to save, run code or contact a model. After an edit, resolve the passage against the current source and confirm any changed content.

[Owner guide](research-ui/docs/CONTRACT.org) · [Mermaid source](diagrams/reuse-context.mmd) · [All decisions](#find-a-decision)

## How do I turn a source into a guide?

**wb-templates** · 2026-12-22

Choose the reader and the question, then select a documentation family. Register the source and its edition. Write a usable example and state which claims come from inspection, saved evidence or a permitted run.

<!-- wb:diagram document-build -->
```mermaid
flowchart TD
    accTitle: How do I turn a source into a guide?
    n_q["Reader task"]
    n_style["Select a family and versioned structure"]
    n_src["Registered source and scope"]
    n_mode{"What kind of evidence is available?"}
    n_read["Describe what inspection establishes"]
    n_saved["Match an existing result to its inputs"]
    n_run{"Is a new run authorized?"}
    n_hold["State that the run was skipped"]
    n_execute["Run within scope and check the result"]
    n_show["Build and inspect the guide"]
    n_done["Keep the source and readable copy"]
    n_q --> n_style
    n_style --> n_src
    n_src --> n_mode
    n_mode -->|Source| n_read
    n_mode -->|Saved result| n_saved
    n_mode -->|New run| n_run
    n_read --> n_show
    n_saved --> n_show
    n_run -->|No| n_hold
    n_run -->|Yes| n_execute
    n_execute --> n_show
    n_hold --> n_show
    n_show --> n_done
```
<!-- /wb:diagram -->

Read the continuous page beside the original. Check the first useful result and one recovery path. A request to document a program does not authorize running it.

[Owner guide](documentation/docs/CONTRACT.org) · [Mermaid source](diagrams/document-build.mmd) · [All decisions](#find-a-decision)

## Where does a diagram come from?

**wb-templates** · 2026-12-22

One row in the sheet table names the component, question, owner guide, edition and starting step. Directed links join the typed steps. A gate has both a permitted route and a refusal.

<!-- wb:diagram ontology-views -->
```mermaid
flowchart TD
    accTitle: Where does a diagram come from?
    n_owner["Owner guide and component catalog"]
    n_records["Typed steps and directed links"]
    n_valid{"Source available and both routes present?"}
    n_fail["Repair the record or withdraw the view"]
    n_file["Generate one Mermaid file"]
    n_md["Copy its text into each Markdown fence"]
    n_same{"Are the copies identical?"}
    n_no["Rebuild affected copies"]
    n_out["Inspect the offline drawing and explanation"]
    n_owner --> n_records
    n_records --> n_valid
    n_valid -->|No| n_fail
    n_valid -->|Yes| n_file
    n_file --> n_md
    n_md --> n_same
    n_same -->|No| n_no
    n_same -->|Yes| n_out
```
<!-- /wb:diagram -->

Edit the records and review the owner when a policy changes. Rebuild the individual Mermaid file and its fenced copies together. A local rendering check cannot predict the exact GitHub renderer edition.

[Owner guide](documentation/docs/CONTRACT.org) · [Mermaid source](diagrams/ontology-views.mmd) · [All decisions](#find-a-decision)

## Which example belongs in a manual?

**documentation** · 1.1.0

Start with a user action and the result they should recognize. Pick a structure from the catalog, keep its version and identify a source for the claim. Use a short example with its prerequisites and side effects.

<!-- wb:diagram documentation -->
```mermaid
flowchart TD
    accTitle: Which example belongs in a manual?
    n_reader["Reader with a task"]
    n_pick["Choose a guide or tutorial"]
    n_source["Current feature and evidence"]
    n_ok{"Does the example match this edition?"}
    n_no["Correct the example or label the gap"]
    n_show["Show action and expected result"]
    n_done["Include the recovery path"]
    n_reader --> n_pick
    n_pick --> n_source
    n_source --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_show
    n_show --> n_done
```
<!-- /wb:diagram -->

If a command can change data, show its boundary before the example. Keep the approved source, expected observation and an explanation of how to recover from a typical error.

[Owner guide](documentation/docs/CONTRACT.org) · [Mermaid source](documentation/diagrams/documentation.mmd) · [All decisions](#find-a-decision)

## How can I check the report and slides together?

**documentation-quarto** · 2026-12-12

Copy the comparison example with its data and notices. Make a change in the copy and render to a fresh directory. Compare one value in both outputs with the supplied CSV.

<!-- wb:diagram documentation-quarto -->
```mermaid
flowchart TD
    accTitle: How can I check the report and slides together?
    n_reader["Reader comparing two formats"]
    n_pick["Copy the example and choose a new directory"]
    n_source["Local assets, CSV, Python and Quarto"]
    n_ok{"Is the renderer ready and the output new?"}
    n_no["Check prerequisites and destination"]
    n_show["Build the report and slides together"]
    n_done["Check one value against the source in both"]
    n_reader --> n_pick
    n_pick --> n_source
    n_source --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_show
    n_show --> n_done
```
<!-- /wb:diagram -->

Keep the local assets and notices together. These synthetic examples teach report preparation. A successful build alone cannot verify a scientific result.

[Owner guide](documentation/examples/quarto-comparison/README.md) · [Mermaid source](documentation/examples/quarto-comparison/diagrams/documentation-quarto.mmd) · [All decisions](#find-a-decision)

## Can I reuse an existing definition?

**ontology** · 1.0.0

Try one real question against a small reviewed record. Select a compatible definition only if the kinds, directed statements and evidence roles preserve the meaning of that question.

<!-- wb:diagram ontology -->
```mermaid
flowchart TD
    accTitle: Can I reuse an existing definition?
    n_need["One question and its source"]
    n_match{"Does the definition fit?"}
    n_custom["Keep a distinct definition"]
    n_draft["Record the evidence and its limits"]
    n_valid["Validate references and directions"]
    n_out["Inspect the answer and a missing source"]
    n_need --> n_match
    n_match -->|No| n_custom
    n_custom --> n_draft
    n_match -->|Yes| n_draft
    n_draft --> n_valid
    n_valid --> n_out
```
<!-- /wb:diagram -->

Keep separate vocabularies when necessary. A comparison between scopes needs an explicit basis and direction. Review any inference with the source owner.

[Owner guide](ontology/ADOPTION.org) · [Mermaid source](ontology/diagrams/ontology.mmd) · [All decisions](#find-a-decision)

## Can I edit what I am reading?

**research-ui** · 0.2.6

The inert reader keeps the original Org text and maps a selection to its source. For an edit, the consuming application must supply a permitted write operation with the expected version.

<!-- wb:diagram research-ui -->
```mermaid
flowchart TD
    accTitle: Can I edit what I am reading?
    n_doc["Original source and revision"]
    n_read["Read rendered text and inspect source"]
    n_do{"What should happen?"}
    n_keep["Keep a source reference"]
    n_auth{"Allowed writer and current version?"}
    n_deny["Reconcile before saving"]
    n_save["Application writes the checked revision"]
    n_doc --> n_read
    n_read --> n_do
    n_do -->|Select| n_keep
    n_do -->|Edit| n_auth
    n_auth -->|No| n_deny
    n_auth -->|Yes| n_save
```
<!-- /wb:diagram -->

If the revision changed, keep the proposed text and resolve the conflict. Images use a permitted application resolver. Viewing a code block never executes it.

[Owner guide](research-ui/docs/CONTRACT.org) · [Mermaid source](research-ui/diagrams/research-ui.mmd) · [All decisions](#find-a-decision)

## Which source owns the published claim?

**scientific-publishing** · 0.4.0

Keep the knowledge in the original document. Use an Org plan to select approved passages and specify the desired output. Review the intermediate Quarto source before rendering.

<!-- wb:diagram scientific-publishing -->
```mermaid
flowchart TD
    accTitle: Which source owns the published claim?
    n_orig["Research source"]
    n_plan["Plan with source locations"]
    n_valid{"Are all selections permitted and current?"}
    n_no["Correct the plan with the owner"]
    n_q["Prepare readable Quarto source"]
    n_kind{"Which output was chosen?"}
    n_web["Inspect a local page"]
    n_talk["Inspect the presentation"]
    n_orig --> n_plan
    n_plan --> n_valid
    n_valid -->|No| n_no
    n_valid -->|Yes| n_q
    n_q --> n_kind
    n_kind -->|Page| n_web
    n_kind -->|Slides| n_talk
```
<!-- /wb:diagram -->

Keep code inert and generated files separate. A local page or a slide deck is a review artifact. Its owner decides whether and where it may be published.

[Owner guide](scientific-publishing/docs/ARCHITECTURE.org) · [Mermaid source](scientific-publishing/diagrams/scientific-publishing.mmd) · [All decisions](#find-a-decision)

## Which Python interface do I need?

**wb-python** · 0.10.1

Use the base SDK to validate a request offline. For work in a Profile, choose its existing owner and a compatible runtime. For managed studies, use an enrolled service and the actual assignment.

<!-- wb:diagram wb-python -->
```mermaid
flowchart TD
    accTitle: Which Python interface do I need?
    n_q["Python caller"]
    n_route{"What should happen?"}
    n_text["Validate explicit text offline"]
    n_profile["Resolve the bound Profile"]
    n_managed["Resolve the enrolled investigation"]
    n_grant{"Correct runtime and current grant?"}
    n_deny["Retain the request locally"]
    n_send["Submit once and keep the operation ID"]
    n_q --> n_route
    n_route -->|Validate| n_text
    n_route -->|Local work| n_profile
    n_route -->|Managed study| n_managed
    n_profile --> n_grant
    n_managed --> n_grant
    n_grant -->|No| n_deny
    n_grant -->|Yes| n_send
```
<!-- /wb:diagram -->

The SDK consumes existing authority. A local validation leaves all services idle. For an uncertain submission preserve the original operation and inspect its status before acting again.

[Owner guide](wb-python/docs/API.org) · [Mermaid source](wb-python/diagrams/wb-python.mmd) · [All decisions](#find-a-decision)

## What runs when I submit a task?

**agent-interface** · 0.2.0

The client submits a bounded operation, parameters and selected references. A fixed worker handles a validated task. The client can inspect progress and retrieve the recorded result or artifact.

<!-- wb:diagram agent-interface -->
```mermaid
flowchart TD
    accTitle: What runs when I submit a task?
    n_c["Client"]
    n_req["Operation and inputs"]
    n_ok{"Registered operation and valid parameters?"}
    n_no["Refuse before dispatch"]
    n_submit["Submit to the fixed worker"]
    n_status["Follow the assigned task"]
    n_done["Retrieve a result or recorded error"]
    n_c --> n_req
    n_req --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_submit
    n_submit --> n_status
    n_status --> n_done
```
<!-- /wb:diagram -->

Returned code is text. A request cannot choose arbitrary Python, shell commands or paths. A worker under the same account has no independent isolation guarantee.

[Owner guide](agent-interface/docs/ARCHITECTURE.org) · [Mermaid source](agent-interface/diagrams/agent-interface.mmd) · [All decisions](#find-a-decision)

## How do I start with the Studio workspace template?

**wb-studio** · 0.4.0

Choose a declarative workspace template. Prepare a new directory and synthetic inputs. Inspect the configuration before opening it with a separately selected Studio application.

<!-- wb:diagram wb-studio -->
```mermaid
flowchart TD
    accTitle: How do I start with the Studio workspace template?
    n_t["Selected workspace template"]
    n_dst["Choose a new destination"]
    n_ok{"Fresh path inside the permitted location?"}
    n_no["Preserve the existing location"]
    n_make["Create synthetic inputs and configuration"]
    n_out["Review before opening in Studio"]
    n_t --> n_dst
    n_dst --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_make
    n_make --> n_out
```
<!-- /wb:diagram -->

This package supplies only the workspace generator. The kit creates the starting files. The application owns the live workspace. Existing destinations and links that escape the approved path must be rejected.

[Owner guide](wb-studio/docs/CONTRACT.org) · [Mermaid source](wb-studio/diagrams/wb-studio.mmd) · [All decisions](#find-a-decision)

## How do I read a data column?

**scientific-io** · 0.1.1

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

[Owner guide](scientific-io/docs/CSV.org) · [Mermaid source](scientific-io/diagrams/scientific-io.mmd) · [All decisions](#find-a-decision)

## How do I prepare a monochrome figure?

**plot-styles** · 0.2.1

Begin with a checked data mapping. Choose the personal style and its color or monochrome mode. Keep the same quantities and units in both outputs.

<!-- wb:diagram plot-styles -->
```mermaid
flowchart TD
    accTitle: How do I prepare a monochrome figure?
    n_data["Checked series and units"]
    n_mode{"Which personal style mode?"}
    n_color["Use the color settings"]
    n_mono["Use the monochrome settings"]
    n_check{"Are all series distinguishable?"}
    n_stop["Adjust the presentation before export"]
    n_done["Keep the mapping and chosen style"]
    n_data --> n_mode
    n_mode -->|Color| n_color
    n_mode -->|Monochrome| n_mono
    n_color --> n_check
    n_mono --> n_check
    n_check -->|No| n_stop
    n_check -->|Yes| n_done
```
<!-- /wb:diagram -->

Inspect line distinctions, tick labels and legend at the final size. A change of appearance cannot verify a scientific result.

[Owner guide](plot-styles/docs/DEVELOPER.org) · [Mermaid source](plot-styles/diagrams/plot-styles.mmd) · [All decisions](#find-a-decision)

## How can I reuse the paper style?

**wb-style** · 0.2.0

Use the researcher-derived style settings with neutral data first. Check the axes, spines, type and ticks. Then supply values and labels from the new research task.

<!-- wb:diagram wb-style -->
```mermaid
flowchart TD
    accTitle: How can I reuse the paper style?
    n_src["Style settings and source credit"]
    n_demo["Render a neutral example"]
    n_check{"Are ticks and labels legible?"}
    n_no["Review scale and layout"]
    n_map["Apply to separately supplied values"]
    n_out["Keep the figure and source credit"]
    n_src --> n_demo
    n_demo --> n_check
    n_check -->|No| n_no
    n_check -->|Yes| n_map
    n_map --> n_out
```
<!-- /wb:diagram -->

This edition contains plotting support only. Keep the original style attribution and applicable notices. The appearance settings contain no authorization to distribute the paper or reuse its data.

[Owner guide](wb-style/docs/STYLE_AND_VALIDATION.org) · [Mermaid source](wb-style/diagrams/wb-style.mmd) · [All decisions](#find-a-decision)

## Which BD-MC result can I compare?

**bd-mc** · 0.1.0

Select the model and observable before comparing runs. The portable baseline, modern component tests and equilibrium exchange use different references. For equilibrium pressure, pair the saved observations with their sampling conditions.

<!-- wb:diagram bd-mc -->
```mermaid
flowchart TD
    accTitle: Which BD-MC result can I compare?
    n_ask["Model and observable"]
    n_select{"Which question?"}
    n_one["Compare baseline replay"]
    n_two["Inspect topology and clock tests"]
    n_three["Read equilibrium observations"]
    n_gate{"Same conditions and observable?"}
    n_no["Report the differences in scope"]
    n_ok["Compare with the matching reference"]
    n_ask --> n_select
    n_select -->|Portability| n_one
    n_select -->|Component| n_two
    n_select -->|Equilibrium| n_three
    n_one --> n_gate
    n_two --> n_gate
    n_three --> n_gate
    n_gate -->|No| n_no
    n_gate -->|Yes| n_ok
```
<!-- /wb:diagram -->

An MC sweep counts attempts. It supplies no physical transport time. Equilibrium agreement cannot establish the behavior of the active shear controller.

[Owner guide](wb-bd-mc/docs/MODERNIZATION_LEVELS.org) · [Mermaid source](wb-bd-mc/diagrams/bd-mc.mmd) · [All decisions](#find-a-decision)

## Which mBLA level should I open?

**mbla-cpp** · published-parent-a49049c

Choose Level 1 to reproduce the portable baseline, Level 2 to inspect the solver organization or Level 3 to connect a transport provider through the Level 2 case driver.

<!-- wb:diagram mbla-cpp -->
```mermaid
flowchart TD
    accTitle: Which mBLA level should I open?
    n_ask["Calculation goal"]
    n_level{"Which capability?"}
    n_lone["Level 1 portable replay"]
    n_ltwo["Level 2 numerical organization"]
    n_lthree["Select a Level 3 transport provider"]
    n_ok{"Within its supported range?"}
    n_no["Revisit the closure and test domain"]
    n_done["Compare against the Level 2 reference"]
    n_ask --> n_level
    n_level -->|Replay| n_lone
    n_level -->|Inspect| n_ltwo
    n_level -->|Compose| n_lthree
    n_lthree --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_done
```
<!-- /wb:diagram -->

This example uses the published parent a49049c. Use the evidence for the selected numerical convention and physical regime. A comparison in a local equilibrium example cannot validate a new transport law or a cake regime.

[Owner guide](wb-mbla/README.md) · [Mermaid source](wb-mbla/diagrams/mbla-cpp.mmd) · [All decisions](#find-a-decision)

## How do I check a baseline replay?

**mbla-cpp-modern-lv1** · published-parent-a49049c

Use the declared build and frozen case. Use inlet_velocity_order set to 1 for historical replay and check the saved observables. Compare the output under the declared tolerances.

<!-- wb:diagram mbla-cpp-modern-lv1 -->
```mermaid
flowchart TD
    accTitle: How do I check a baseline replay?
    n_input["Frozen Level 1 case"]
    n_same{"Matching solver and inlet convention?"}
    n_no["Identify the right case first"]
    n_run["Replay in a fresh directory"]
    n_compare["Compare with the frozen reference"]
    n_done["Report deviations and tolerances"]
    n_input --> n_same
    n_same -->|No| n_no
    n_same -->|Yes| n_run
    n_run --> n_compare
    n_compare --> n_done
```
<!-- /wb:diagram -->

Keep the comparison fixtures unchanged. Later numerical corrections require a separate comparison against their own stated reference.

[Owner guide](wb-mbla/modern-lv1/docs/VALIDATION.org) · [Mermaid source](wb-mbla/modern-lv1/diagrams/mbla-cpp-modern-lv1.mmd) · [All decisions](#find-a-decision)

## Where do I inspect an iteration?

**mbla-cpp-modern-lv2** · published-parent-a49049c

Follow the validated case through the hydraulic solve and transverse calculations. Inspect the wall update and applicable cake search before reading the convergence and analysis outputs.

<!-- wb:diagram mbla-cpp-modern-lv2 -->
```mermaid
flowchart TD
    accTitle: Where do I inspect an iteration?
    n_input["Validated case and workspace"]
    n_axial["Solve axial hydraulics"]
    n_cross["Compute transverse quantities"]
    n_wall["Inspect the wall and cake update"]
    n_ok{"Did the iteration meet its criterion?"}
    n_no["Inspect the residual and stop reason"]
    n_done["Read the matching analysis output"]
    n_input --> n_axial
    n_axial --> n_cross
    n_cross --> n_wall
    n_wall --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_done
```
<!-- /wb:diagram -->

Use the current Level 2 validation record for the inlet reconstruction. Check the optional Python kernel against its own evidence. Do not mix outputs from differing conventions.

[Owner guide](wb-mbla/modern-lv2/docs/LEVEL_2.org) · [Mermaid source](wb-mbla/modern-lv2/diagrams/mbla-cpp-modern-lv2.mmd) · [All decisions](#find-a-decision)

## Edit these diagrams

The [operational records](diagrams/records.json) name the component, scope, direction, choice, condition and stop. Each sheet records its source and edition. Refer to a diagram by collection and ID together. The Studio template and application are separate. Use the diagram tools in the documentation template with the reviewed wb-ontology reader. Prepare a fresh candidate and compare the raw file with each Markdown fence before replacing a copy. A reader needs neither tool to open this page.

## Author and project information

Gunwoo Park is the author and Project Director of [Agentic Workbench](https://github.com/gwpark-git/agentic-workbench).

## AI generation details

OpenAI Codex (GPT-6) assisted with the English explanations, diagrams and local checks. The diagrams describe the named source edition. A site must verify its own configuration and permissions.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| **wb documentation and wb-ontology** | Gunwoo Park. The documentation template 1.1.0 projects operational records checked with wb-ontology 0.1.0. Retain the [project license](LICENSE) and separate component notices. |
| **Mermaid and the offline reader** | Mermaid 11.6.0 in Quarto 1.8.26 drew the local diagrams. Retain the Mermaid MIT notice if distributing the renderer. The reader contains static drawings only. GitHub selects its own renderer. |
| **Local tools** | CPython 3.13.5 checked the records. Pandoc 3.6.3 converted Markdown. Keep the PSF and GPL notices respectively with any redistributed tools. |
| **Offline artwork** | Node.js 24.22.2 and Playwright Core 1.65.0 drove Chromium 156.0.8078.79 to render SVG locally. Retain the Node MIT, Playwright Apache 2.0 and Chromium BSD and third-party notices if redistributing the tools. |
