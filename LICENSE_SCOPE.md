# License scope

The root [MIT license](LICENSE) is the shared grant for project-owned material
identified below. Distinct copyright notices, scope statements and third-party
terms remain with the material they cover. A detached export or wheel carries
the license and notices applicable to its contents.

| Material | Grant and attribution | Exceptions and standalone copies |
|---|---|---|
| [Org workspace](research-ui/LICENSE) | Child MIT grant. Keep the [notice](research-ui/NOTICE.md). | The offline build includes other libraries. Keep its generated acknowledgements, including math and font terms. |
| [Local task library](agent-interface/LICENSE) and [documentation tools](scientific-publishing/LICENSE) | First-party MIT. Keep the [task](agent-interface/NOTICE.md) and [publishing](scientific-publishing/NOTICE.md) notices. | Neither user inputs nor tools installed to run these examples acquire the source license. |
| [Learning exercises](methods/README.md) | Each new exercise includes its own MIT text. | Referenced Plugins are separate distributions. |
| [Ontology Template](ontology/README.md) and [worked decision](methods/ontology-decisions/README.md) | Gunwoo Park. Retain the [child MIT grant](ontology/LICENSE) and [notice](ontology/NOTICE.md) for the definitions, illustration and example records. | For the linked worksheet and slides retain the [MIT license](methods/ontology-decisions/views/LICENSE), [Template notice](methods/ontology-decisions/views/NOTICE.md) and [renderer notices](methods/ontology-decisions/views/THIRD_PARTY_NOTICES.md). The separate wb-ontology Plugin retains its own terms. |
| Collection guides, workspace scaffold and synthetic three-role example | Root MIT for project-owned material directed by Gunwoo Park | The independently copyable [Studio kit](wb-studio/README.md) carries its own license. |
| `wb-python` SDK | [MIT](wb-python/LICENSE) for the selected first-party SDK | Carry the package [notice](wb-python/NOTICE.md) with a detached copy. Optional dependencies retain their own terms. |
| `wb-bd-mc` | [Package MIT](wb-bd-mc/LICENSE) preserves the original 2020 and current attribution | The combined package and its wheels carry this grant. [Notices](wb-bd-mc/NOTICE.md) cover retained Apache-2.0 HI, PCG32 and other sources. |
| `wb-mbla` | [Root MIT](LICENSE) for the new authored adaptation where the [mBLA scope](wb-mbla/LICENSE) applies it | Inherited C++ and fixtures have separate scope. Keep the [third-party notices](wb-mbla/THIRD_PARTY_NOTICES.org) and level-specific scope files. CMake installation and detached export carry the shared MIT text as `LICENSE.NEW`. |
| mBLA profile explorer | Authored viewer and retained renderer notices | React terms and the original reference data are described in the [profile explorer data guide](wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md). The data are outside the shared MIT grant. |
| `scientific-io` | [CSV MIT scope](scientific-io/LICENSE_CSV) | The wheel carries its two license files and [notice](scientific-io/NOTICE.md). |
| `plot-styles` and `wb-style` | Root MIT for project-owned presets, adapters and examples | The wheel build reads local MIT copies and retains the [plot-style notices](plot-styles/NOTICE.md) and [wb-style notices](wb-style/NOTICE.md). |
| Quarto documentation example | Root MIT for first-party source and synthetic data | The independently copyable kit carries its copy and [renderer and font notices](documentation/examples/quarto-comparison/THIRD_PARTY_NOTICES.md). |
| BD–MC equilibrium EOS example | Root MIT covers the new documentation | The retained CSV and figures have separate [research provenance](examples/bdmc-eos/README.md). |

GSL is separately installed GPL software linked by some C++ targets. This source
candidate does not bundle linked binaries or establish combined binary release
rights. NumPy, SciPy, Matplotlib, cycler and cmcrameri retain their actual terms.
Authentic batlow data come from installed cmcrameri, not vendored data or an AI
substitute. The documentation examples embed font subsets in rendered artifacts.
The cited paper's CC BY notice does not license separate source/data/model files.

Gunwoo Park holds the rights to his mBLA and BD–MC projects and directs selection of this source edition. Historical origin notes identify the scope known at the time of those editions. The grants and third-party notices shipped with each selected component govern reuse.

## When making another distribution

The previous distribution includes inherited mBLA solver material, validation fixtures and embedded reference results. Review the [original conditions](wb-mbla/LICENSE) and obtain the necessary permission before republishing restricted material. Treat the [EOS measurements and plots](examples/bdmc-eos/README.md) separately, too. The presence of earlier copies or a successful integrity check does not grant redistribution rights. This update adds no solver or measurement data.

## Documentation 1.2.0

Gunwoo Park directed the collection. The [documentation grant](documentation/LICENSE) covers first-party template source and tools. Keep the [presentation notice](documentation/presentation/NOTICE.org) and the [comparison kit notices](documentation/examples/quarto-comparison/THIRD_PARTY_NOTICES.md) with their files. The scientific packages, fixtures, example data and external renderers retain their own terms.
