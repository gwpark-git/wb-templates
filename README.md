# wb-templates

[AI-generated text](#ai-assistance) · Project direction by **Gunwoo Park** · wb-templates 0.9.0

**How should I check a result?** Pick the saved table and its units, follow a documented example or specify the assumptions for a new calculation. Verify the dependencies before making a copy. Use a fresh output directory and retain the original sources. Each reuse decision needs evidence for the intended conditions.

[Workflow diagrams](WORKFLOWS.md) · [Offline guide](WORKFLOWS.html) · [Nine terminal examples](SCRIPTS.md) · [Offline examples](SCRIPTS.html) · [Diagram records](diagrams/records.json)

**Documentation 1.1.0.** [Choose a structure](documentation/README.md#use-a-document-structure) from thirteen options. Record the expected result and refusal before a test. Keep [the same verification list](documentation/docs/VERIFICATION.org#verification-list) for later reviews. On a stable workflow, share one run when it shows all the required outcomes. Keep independent approvals separate. Use `--template documentation` for the tools or `--template documentation-quarto` for the comparison example.

[Open mBLA interactive validation](wb-mbla/modern-lv2/tools/profile-explorer.html)

**Setting up the Workbench?** Choose `wb-templates` once. The reviewed wb Plugin Installer 0.5.0 finds a unique sibling Plugins collection. Otherwise give `--plugins /absolute/path` to the reviewed Plugins directory. See `wb-plugin-installer/references/first-use.org` in Plugins. Choose `minimum` for the essentials and the [short exercise](ontology/practice.md), or `normal` for the regular Plugins and the supplied Templates. Finish with `doctor`. For Applications as well, choose `wb-applications` instead. Copying a single Template on its own still follows its own guide.

Reusable scientific templates from **Agentic Workbench (wb)**. Copy a small working scientific kit with its
assumptions, examples, tests and provenance, then adapt it to your problem.

[German](README.de.md) / [Korean](README.ko.md) / [Catalog](templates.json) / [Copying contract](PACKAGING.org) /
[License scope](LICENSE_SCOPE.md)

**Work from a saved question.** [Turn a notebook into a reading](scientific-publishing/docs/NOTEBOOK.org), [find an equation in a two-pane Org view](research-ui/examples/org-workspace/README.md) or [follow a job without blocking the next question](agent-interface/README.md). [What changed in 0.8.0](documentation/changes-0.8.0.md) · [Short exercises](methods/README.md)

**0.9.0 · [research-ui 0.2.6](research-ui/README.md)** · Read a saved result, fold a code block or inspect an embedded image. The application controls saving, execution and messaging.

**Which records can we afford to lose?** Does 03/04 mean 3 April or 4 March? [Try the offline worksheet](methods/ontology-decisions/views/report.html), [view the slides](methods/ontology-decisions/views/slides.html) or [follow the example by hand](methods/ontology-decisions/README.md). [What changed in 0.7.0](documentation/changes-0.7.0.md)

**From data to a report.** [Check a 4 ms measurement and recover a pressure value](documentation/collection-guide/_guide.md). Start with an existing [Quarto style](documentation/examples/quarto-comparison/README.md). Its last table connects short labels to full file hashes. [Changes since 11 December](documentation/changes-0.6.1.md)

**Project direction by Gunwoo Park.** The current collection includes computational software, a Python SDK and a workspace generator. Start with a synthetic measurement you can inspect offline. [Three-role example](examples/affiliated-agents/README.md) · [Changes since the November edition](documentation/changes-0.6.0.md)

[Documentation](documentation/README.md) /
[Collection guide](documentation/collection-guide/_guide.md) /
[Report and Python guide previews](documentation/README.md#documentation-families)

Use the [Quarto comparison example](documentation/examples/quarto-comparison/README.md)
when you want a copyable report and slide project for your own analysis.

Project-owned plotting styles and their
adaptations share the collection MIT grant. Matplotlib and cmcrameri keep
their stated third-party terms.

## Before reading the AI-generated documentation

Here is a brief overview of what wb-templates means to me (I wrote this part myself, while other content is AI-generated). Basically, I wanted to build my own Agentic AI environment to support and accelerate my research activities. This ranges from simplified tests of various modeling techniques to combining different simulations, such as multiscale simulations. Sometimes, I want to use the same interface for simulations at different scales, such as microscopic and macroscopic scales. Sometimes, I want to evaluate physical quantities using my own definitions and analysis styles. Moreover, scientific verification often follows different practices depending on the research field and laboratory.

In this regard, whenever I try to develop a final application, I encounter similar issues with my old code. I need a suitable "development interface" in which individual functionalities can be developed separately, evolve, or become obsolete over time, with only those that survive this process becoming part of the final contribution. In fact, many of the tests themselves are meaningful in establishing appropriate scientific protocols, even though they are not included in the final results.

The current wb-templates are designed to reduce this recurring overhead in establishing development and verification protocols, while providing an efficient starting point for new research activities. Many of the templates are derived from existing open-source codes whose architectures and functionalities may be outdated, but whose underlying physical models are well established.

Thus, using wb-plugins as a methodological foundation, I pursue modernizing existing scientific codes while exploring simpler ways to integrate different physical mechanisms.

In addition, I include a Python interface and other functionalities (e.g., Quarto-based documentation workflows) to reduce repetitive effort across similar tasks.

Gunwoo Park, 26 Nov. 2026


## Scientific Composability for Multiscale Simulation

These independent presets help prepare computations, read outputs and present
results. For example, a particle simulation can produce a table of validated
transport properties with units and an applicable concentration range. A
continuum solver can consume an interpolated value from that table. A
plotting preset can then present both datasets in a common style.

- **Level 1 Modernization** preserves a runnable baseline and maps interfaces and architecture.
- **Level 2 Modernization** preserves the numerical architecture and verifies changed operations and retained outputs.
- **Level 3 Modernization** aims at scientific composability for multiscale
  simulation and checks that independent components can exchange a defined
  physical quantity.

An internal BD–MC and mBLA project has exercised live transport-property
evaluation. The practical workflow interpolates a table of precomputed
properties to reduce evaluation time. Live evaluation is being extended to
conditions that need a fresh property calculation. A future ML surrogate
could use the same interface after validation over its applicable range.

The Scientific Modernization plugin in the companion wb-plugins collection
owns the workflow. A shared soft-matter
validation layer for pressure, diffusivity and stress is planned. Use the
template's own evidence when deciding whether a particular result is ready for use.

## Where should I start?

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

[Mermaid source](diagrams/choose-input.mmd) · [All decisions](WORKFLOWS.md)

## Start with a task

- **Check a measurement before assigning work.** Run `python3 -B examples/affiliated-agents/inspect_measurement.py` from the repository root. Read the row for preparation A at 4 ms and compare the three questions about missingness, units and the physical observable. [Worked example](examples/affiliated-agents/README.md)
- **Validate a request offline.** Install the Python 3.11+ SDK on POSIX and validate a JSON message. Inspect its schema before considering a connected operation. [SDK quickstart](documentation/wb-python-preset.md)
- **Create a workspace.** Generate a synthetic configuration and inspect its file pins in a new directory. [Studio creation kit](wb-studio/README.md)
- **Inspect a scientific result.** Open the [mBLA regression](wb-mbla/modern-lv2/tools/profile-explorer.html)
  to compare the archive and replays at both stored sections. Select **Site
  hollow-fibre reference** for saved concentration and flow through a probe point.
- **Recover an older solver.** Follow the [BD–MC build and verification guide](wb-bd-mc/docs/BUILD_AND_USAGE.md)
  to run a retained calculation before changing it.
- **Compare a particle simulation with an equation of state.** Open the
  [BD–MC Carnahan–Starling example](examples/bdmc-eos/README.md) for the retained
  soft-repulsive BD and hard-sphere MC results, figures and sampling scope.
- **Present a comparison.** Use the [CSV plotting example](#try-plotting) to generate
  PNG and PDF outputs, then reuse the Quarto example to share methods and evidence.

The [functional reference](documentation/collection-guide/_reference.md)
links implementation, configuration, inputs and checks for each area.

With the SDK installed locally, `wb-python validate` reads request JSON from stdin. A managed receipt requires a configured owner, selected Profile/Thread and the original operation. A browser, Client or Notebook deployment has its own setup. [SDK installation and worked request](documentation/wb-python-preset.md)

## Validation examples

![mBLA cylinder selector with axial and outlet radial profiles](wb-mbla/modern-lv2/docs/validation-screenshot.png)

mBLA regression comparison. The saved CASE2 reference uses nominal TMP 1.15 kPa and b = 1. [Open the mBLA profile explorer](wb-mbla/modern-lv2/tools/profile-explorer.html)

![BD–MC equilibrium pressures compared with the Carnahan–Starling equation of state](examples/bdmc-eos/equation_of_state.png)

Equilibrium equation of state. Original and repeat runs of LAMMPS soft-cosine BD and native hard-sphere Metropolis MC are compared with Carnahan–Starling. [Open the EOS example](examples/bdmc-eos/README.md)

## Templates

The 13 rows in this overview give 15 export choices. In addition to the complete mBLA example, you can copy `mbla-cpp-modern-lv1` or `mbla-cpp-modern-lv2` separately.

| Template | Useful starting point | Checked scope / boundary |
|---|---|---|
| [Plot styles](plot-styles/README.md) | One personal Matplotlib style, color/monochrome modes, layouts and legends | Appearance and synthetic examples. Collection MIT and upstream notices. |
| [wb-style](wb-style/README.md) | Researcher-authored script style, neutral synthetic CSV example | Import `wb_style`. Collection MIT and upstream notices. |
| [CSV data I/O](scientific-io/README.md) | Explicit column selection and finite numeric validation | Header-aware CSV inspection and explicit numeric selection. |
| [Documentation](documentation/README.md#use-a-document-structure) | Choose a structure, plan a guide and check the decisions against its source. | 1.1.0 with thirteen structures. The diagram check requires the separate wb-ontology reader. |
| [Quarto documentation](documentation/examples/quarto-comparison/README.md) | Continuous report, slide deck and source editing guide | Synthetic physical-quantity and source comparisons, with local build inputs. |
| [wb-bd-mc](wb-bd-mc/README.md) | C++17/Python scientific modernization example | Selected checks of original behavior. RPY, SD and post-processing await scientific validation. |
| [Ontology](ontology/README.md) | Compare evidence for a decision or count archive space using a different vocabulary. | Export `ontology` 1.0.0. To compute the views, supply wb-ontology 0.1.0 from wb-plugins and Python 3.11+ on POSIX. |
| [research-ui](research-ui/README.md) | Org workspace and source references | Edit an invented calibration note, copy a dated entry and export the reading. Supply Node to build the example once. |
| [agent-interface](agent-interface/README.md) | Local tasks and typed artifacts | Follow an asynchronous example by job ID. No service is started on installation. |
| [scientific-publishing](scientific-publishing/README.md) | Saved Notebook and Org to Quarto | Keep code inert and inspect a numerical example offline. Rendering needs a separate Quarto installation. |
| [wb-python](wb-python/README.md) | Installable 0.10.0 Python SDK for work requests and Profile interfaces | Base validation is offline. Native operations require the named owner and deployment. |
| [wb-studio](wb-studio/README.md) | 0.4.0 workspace creation kit | Runs locally with Python 3.11+ on POSIX. The generated recipe is inert. |
| [wb-mbla](wb-mbla/README.md) | Level 1 and 2 solver packages, Level 3 transport interface, Python/Numba cake search and [offline profile explorer](wb-mbla/modern-lv2/tools/profile-explorer.html) | The explorer opens the recorded reference comparison, with all eight full cases and three coverage summaries. See the [data guide](wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md). |

[BD–MC Modernization Levels 1–3](wb-bd-mc/docs/MODERNIZATION_LEVELS.org) covers
the retained regression, current solver components, and bounded Level 3
property exchange. The [hydrodynamics guide](wb-bd-mc/docs/HI_SD.md) describes
RPY and SD, whose scientific validation remains open.

The [mBLA modernization overview](wb-mbla/docs/MODERNIZATION.md) covers the JCP 2026
reference, the Python/Numba cake search, and the tested Level 3 transport
interface. The [interactive profile explorer](wb-mbla/modern-lv2/tools/profile-explorer.html)
opens the [embedded reference regression](wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md#load-the-recorded-cylinder-regression),
starting at CASE2 (`b = 1`, nominal TMP 1.15 kPa). Both profiles stay visible.
Select from 200 axial stations or 400 samples at the outlet; the radial probe
shows `y/R`, `r/R` and `y/δ_CP`. To build the Level 3 provider example, keep
it with the Level 2 solver in the same mBLA package.

## Copy, verify and adapt

Before installing or building, run these checks in the clean collection. Keep that copy intact. Use a separate working copy for the remaining commands.

```sh
python3 -B tools/verify_manifest.py
copies="$(mktemp -d)"
python3 -B tools/export_template.py --template plot-styles --destination "$copies/plot-styles"
```

An independent copy retains its license, notices, tests and provenance.
Install the selected child's declared dependencies separately. Choose a new destination. The copy tool accepts regular source files.

[Validation and reproduction](provenance/VALIDATION.org) describes the tested behavior and replay commands. Run the chosen child's documented
tests. A smoke test, regression, physical consistency check and scientific
acceptance establish different things. Fonts/TeX may differ; no pixel identity
with published figures is claimed. Styles do not infer units, transform data,
select a physical model or validate a solver.

Org files are plain text. Markdown `#`/`##` correspond to Org
`*`/`**`, and `[[file:path][label]]` is a local link. The collection
provides its README in English, German and Korean. Technical guides use English.

## Build the HTML site

Read the [documentation index](documentation/README.md) on GitHub for the
Markdown and Org guides. To build the complete browser version, install
Python 3.10 or later and Quarto 1.8.26, then run these commands from the
repository root in a POSIX shell:

```sh
site="$(mktemp -d)/wb-templates-site"
python3 -B tools/build_html.py --quarto "$(command -v quarto)" --output "$site"
python3 -m http.server --bind 127.0.0.1 --directory "$site" 8765
```

Open <http://127.0.0.1:8765/> while the server is running. The builder renders
Markdown and Org pages, the collection handbook and the Python guide preview
into a separate directory with the bundled tools, slides and data. It
follows the distribution manifest's file list and reads the current contents
of those files, so you can rebuild after editing a guide. The command runs
no scientific model or documentation code block.

For the standalone Quarto report and Reveal.js deck, see their [render instructions](documentation/examples/quarto-comparison/README.md#render-the-example).

## Try plotting

Python 3.10+ and each child's declared dependencies are required. From this collection, in your chosen environment:

```sh
python3 -m pip install ./plot-styles ./scientific-io
python3 -B examples/plot_csv.py --output /tmp/my-new-wb-plot
```

The example creates its own explicitly synthetic CSV and produces PNG/PDF plus
rendering metadata in a new directory. It does not run a scientific solver.
Choose another new output name if that directory already exists. To view layout
and legend examples, run `plot-styles/examples/render_examples.py --output` with
a new path after installing the plotting packages.

```python
import matplotlib.pyplot as plt
from wb_plot_styles import style_context

with style_context(color_mode="monochrome") as rendering:
    fig, ax = plt.subplots(figsize=rendering["defaults"]["figsize"])
    ax.plot([0, 1], [0, 1], marker="o")
    ax.set(xlabel="x (synthetic)", ylabel="y (synthetic)")
    fig.savefig("my-figure.pdf", bbox_inches="tight")
```

The common `personal` style has two presentation modes: `color` (default,
authentic batlow cycle) and `monochrome` (black with distinct line styles).
Geometry, text and line widths are shared. Source author/year information stays
in provenance. Use explicit appearance overrides for project-specific sizes.

## Attribution and licensing

Preserve Gunwoo Park's original authorship, retained third-party attribution and
[scientific and software citations](CITATION.cff). Scientific and software checks have the scope described in the [validation guide](provenance/VALIDATION.org).
Human direction, performed checks and human review are distinct.
The root [MIT license](LICENSE) covers newly authored common material, subject to
[child-specific exceptions](LICENSE_SCOPE.md). Apache-derived HI material keeps
its license/NOTICE, and separately installed dependencies keep their own terms.
The source packages carry no dependency binaries or separate font packages.
Rendered publications can embed font subsets. The plotting source carries
the collection MIT grant and the applicable upstream notices.

## Plotting authorship and color references

Gunwoo Park authored the original paper plotting scripts and style. The examples contain unrelated synthetic data, not original paper filenames, schemas or results. See [style/paper and batlow references](wb-style/REFERENCES.md) and the [actual cmcrameri1.10 MIT notice](plot-styles/THIRD_PARTY_NOTICES/cmcrameri-1.10-LICENSE.txt).

## Author and project information

**Author and Project Director:** Gunwoo Park. [Citation metadata](CITATION.cff)

Project overview: <https://github.com/gwpark-git/agentic-workbench>  
wb-templates repository: <https://github.com/gwpark-git/wb-templates>

### AI assistance

OpenAI Codex assisted with drafting and editing the documentation under
Gunwoo Park's direction. [Documentation provenance](provenance/DOCUMENTATION_PROVENANCE.json)
