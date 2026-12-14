# wb-templates 0.6.1 reader and comparison kit

Gunwoo Park directs the project. [Documentation provenance](../provenance/DOCUMENTATION_PROVENANCE.json)

Relative to the [11 December public collection](https://github.com/gwpark-git/wb-templates/tree/5f42918cd079e2e386f7d9ccad22c99175e76f77), the catalog keeps ten entries. This patch changes the explanation and comparison materials. The scientific calculations, recorded observations and wb-python 0.9.0 implementation keep their previous scope. For the addition of the executable SDK and the role examples, see the [0.6.0 comparison](changes-0.6.0.md).

- **Inspect the evidence.** The [collection guide](collection-guide/_guide.md) shows why the two averages at 4 ms need counts and why selecting a pressure requires the edition. The [SDK guide](../wb-python/docs/SDK.org) separates validating a message from computing the answer.
- **Know where the samples exist.** The [mBLA diagram](../wb-mbla/modern-lv2/docs/PROFILE_EXPLORER.md) locates the wall and outlet observations. An arbitrary interior profile requires additional data.
- **Adapt a report.** Copy the [Quarto comparison kit](examples/quarto-comparison/README.md). The [report](examples/quarto-comparison/report.html), [slides](examples/quarto-comparison/slides.html) and [PDF](examples/quarto-comparison/slides.pdf) show a compact software table and complete file identity. Replace the illustrative notices with the materials actually used and regenerate the ID table after changing inputs. Required notices stay with their materials.

The measurement reader is offline. The synthetic calculation shown in the report is a presentation example. It supplies no new scientific qualification. Using a real specialist still needs a compatible authorized runtime.
