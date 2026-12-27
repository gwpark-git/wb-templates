## Functional reference

Use these links to check the implementation behind a task. For each package, start with its entry point, then follow its source, configuration, data and verification notes. The owning guides describe the individual operations.

| Area | Use and configuration | Implementation, data and checks |
|---|---|---|
| Collection inventory and copying | [Catalog](../../templates.json), [copying contract](../../PACKAGING.org) | [Exporter](../../tools/export_template.py), [manifest verifier](../../tools/verify_manifest.py), [verification and reproduction](../../provenance/VALIDATION.org) |
| Plot styles | [Installation, presets and examples](../../plot-styles/README.md) | [Style operations, preset schema, dependencies and tests](../../plot-styles/docs/DEVELOPER.org) |
| wb-style | [Using the extracted plotting style](../../wb-style/README.md) | [Style keys, font settings and verification](../../wb-style/docs/STYLE_AND_VALIDATION.org), [source and palette references](../../wb-style/REFERENCES.md) |
| Scientific CSV I/O | [Inspecting headers and reading selected columns](../../scientific-io/README.md) | [CSV functions, errors, numeric data contract and tests](../../scientific-io/docs/CSV.org), [plotting integration example](../../examples/plot_csv.py) |
| BD–MC build and runtime | [Build, inputs and CLI](../../wb-bd-mc/docs/BUILD_AND_USAGE.md), [C++ and Python components](../../wb-bd-mc/modern/README.md) | [Code and binding guide](../../wb-bd-mc/docs/CODE_GUIDE.org), [modernization levels](../../wb-bd-mc/docs/MODERNIZATION_LEVELS.org), [tests and recorded evidence](../../wb-bd-mc/docs/VALIDATION.md) |
| BD–MC scientific analysis | [Equilibrium pressure and structure](../../wb-bd-mc/docs/EQUILIBRIUM_EOS.org), [self and collective diffusion](../../wb-bd-mc/docs/DIFFUSION.org) | [HI equilibrium](../../wb-bd-mc/docs/HI_EQUILIBRIUM.org), [RPY and SD status](../../wb-bd-mc/docs/HI_SD.md), [post-processing](../../wb-bd-mc/docs/POSTPROCESSING.md), [Metal benchmark](../../wb-bd-mc/docs/METAL_BENCHMARK.org) |
| BD–MC EOS worked example | [Soft-repulsive BD and hard-sphere MC](../../examples/bdmc-eos/README.md) | [Retained comparison CSV](../../examples/bdmc-eos/equation_of_state.csv), [PDF](../../examples/bdmc-eos/equation_of_state.pdf), [PNG](../../examples/bdmc-eos/equation_of_state.png) |
| Python SDK | [Offline installation and request validation](../wb-python-preset.md), [SDK guide](../../wb-python/docs/SDK.org) | [Python API](../../wb-python/docs/API.org), [receipt readback](../../wb-python/examples/receipt_readback.py), [managed studies](../../wb-python/docs/MANAGED_STUDIES.org), [visits](../../wb-python/docs/AGENT_VISITS.org) |
| Operational relationships | [Two definitions](../../ontology/README.md) | [Seven review views](../../ontology/METHOD.org), [replay](../../methods/ontology-decisions/replay.py) and [verification](../../ontology/VERIFICATION.org). |
| Workspace creation | [New-directory scaffold](../../wb-studio/README.md) | [Generator](../../wb-studio/create_workspace.py), [workspace contract](../../wb-studio/docs/CONTRACT.org) |
| Three role definitions | [Measurement exercise and two configured routes](../../examples/affiliated-agents/README.md) | [Shared task](../../examples/affiliated-agents/TASK.org), [grouped calculation](../../examples/affiliated-agents/inspect_measurement.py), [worked observations](../../examples/affiliated-agents/expected-observations.md) |
| mBLA solvers and physical models | [Package entry](../../wb-mbla/README.md), [Level 1 build and CLI](../../wb-mbla/modern-lv1/README.md), [Level 2 build and CLI](../../wb-mbla/modern-lv2/README.md), [Level 3 provider and compatibility test](../../wb-mbla/modern-lv3/README.md) | [Scientific model and parameters](../../wb-mbla/modern-lv2/docs/SCIENTIFIC_GUIDE.org), [fixed-point and cake method](../../wb-mbla/modern-lv2/docs/FIXED_POINT_METHOD.org), [Level 3 design and interface](../../wb-mbla/docs/LEVEL_3_DESIGN.org) |
| mBLA cake search and checks | [Python and Numba search](../../wb-mbla/modern-lv2/docs/PYTHON_CAKE.org) | [Level 1 verification](../../wb-mbla/modern-lv1/docs/VALIDATION.org), [Level 2 verification](../../wb-mbla/modern-lv2/docs/VALIDATION.org), [inlet velocity refinement](../../wb-mbla/docs/INLET_VELOCITY.org), [package rights and dependencies](../../wb-mbla/THIRD_PARTY_NOTICES.org) |
| mBLA regression and profile viewer | [Open the recorded comparison](../../wb-mbla/modern-lv2/tools/profile-explorer.html), [modernization and evidence scope](../../wb-mbla/docs/MODERNIZATION.md) | [Coordinate selection, saved profile format, case coverage and verification](../../wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md) |
| Quarto comparison example | [Copy and render the example](../examples/quarto-comparison/README.md), [project settings](../examples/quarto-comparison/_quarto.yml) | [Models and source comparison](../examples/quarto-comparison/_code.md), [data and figure generator](../examples/quarto-comparison/tools/make_example.py), [render command](../examples/quarto-comparison/render.sh), [portable PDF links](../examples/quarto-comparison/tools/portable_pdf.py), [software credits](../examples/quarto-comparison/_software-notices.md), [table generator](../examples/quarto-comparison/tools/digest_table.py) |

See the [collection license scope](../../LICENSE_SCOPE.md) and [documentation provenance](../../provenance/DOCUMENTATION_PROVENANCE.json).


## Independent exports

From the repository root, run `python3 tools/verify_manifest.py`, then `python3 tools/export_template.py --template ID --destination NEW_DIRECTORY`. The ID is the stable selector even when the folder name differs. Each listed child copies source into a fresh destination. Install dependencies or execute an example as a separate step. For a destination-exists error, retain the previous copy and select another name. A hash mismatch calls for comparing the file with the same trusted edition before running it.

| ID | Public path and kind | Dependency and edition marker |
|---|---|---|
| `plot-styles` | `plot-styles/`, plotting package | 0.2.1, Matplotlib and declared palette dependencies. Import `wb_plot_styles`. |
| `wb-style` | `wb-style/`, plotting package | 0.2.0, independent style selection with import `wb_style`. Preserve its palette notices. |
| `scientific-io` | `scientific-io/`, CSV I/O package | 0.1.1, Python 3.10+ and NumPy. Its scope is selected CSV columns. |
| `bd-mc` | `wb-bd-mc/`, computational application | Python package 0.1.0, C++17 and CMake. GSL and backend requirements depend on the build. |
| `mbla-cpp` | `wb-mbla/`, complete solver package | CMake project 0.1.0, C++17 and GSL. Export this ID for the nested Level 3 interface. |
| `mbla-cpp-modern-lv1` | `wb-mbla/modern-lv1/`, standalone solver | CMake project 0.1.0, C++17 and GSL. Use its pressure-inlet example and legacy replay control. |
| `mbla-cpp-modern-lv2` | `wb-mbla/modern-lv2/`, standalone solver | CMake project 0.1.0, C++17 and GSL. Python/Numba is an alternative inner cake-search implementation. |
| `documentation` | [Documentation tools](../README.md#use-a-document-structure), 1.3.0 | Choose a structure, plan a guide, compare decision records and retain verification outcomes. |
| `documentation-quarto` | `documentation/examples/quarto-comparison/`, report and slides | Source edition pinned by the collection manifest. Supply Quarto for rendering. |
| `wb-python` | `wb-python/`, SDK | 0.10.2, POSIX and Python 3.11+. Base request validation works offline after installation. |
| `agent-interface` | [agent-interface](../../agent-interface/README.md), Python library | 0.2.0, Python 3.11+. Local task and artifact contracts. |
| `research-ui` | [research-ui](../../research-ui/README.md), TypeScript | 0.2.0, Node 24 and npm 11 for the example build. Use a copy with the lockfile. |
| `scientific-publishing` | [scientific-publishing](../../scientific-publishing/README.md), Python and Quarto | 0.4.0, Python 3.11+, Quarto 1.8.26 for rendering and Chromium for the optional print path. |
| `ontology` | `ontology/`, template | 1.0.0. For local calculation supply wb-ontology 0.1.1 from wb-plugins, POSIX and Python 3.11+. The [companion example](../../methods/ontology-decisions/README.md) belongs to the collection. |
| `wb-studio` | `wb-studio/`, workspace scaffold | 0.4.1, POSIX and Python 3.11+. Supplies a generator and its inputs. |

The exporter adds `LICENSE.NEW` to mBLA child copies alongside their specific scope and retained notices. For the three-role exercise, copy the complete `examples/affiliated-agents/` folder and retain the collection MIT grant. It is a worked example shared across the collection. [Catalog and rights fields](../../templates.json) · [License scope](../../LICENSE_SCOPE.md) · [November to December](../changes-0.6.0.md) · [Reader changes](../changes-0.6.1.md) · [Ontology addition](../changes-0.7.0.md)

[Notebook, jobs and Org](../changes-0.8.0.md) · [Additional teaching examples](../../methods/README.md)
