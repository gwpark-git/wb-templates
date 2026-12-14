# Scientific publishing examples

For a saved Notebook, [try the fitted-slope exercise](../docs/NOTEBOOK.org).
It uses [a small time series](notebook/series.ipynb), [a reading plan](notebook/custom.json)
and [numeric controls](notebook/panel.json). The measured values are
synthetic. This route needs only Python and Quarto.

Run the synthetic Org example from the scientific-publishing template folder.
Use Python 3.11 or newer with the dependencies in [requirements.txt](requirements.txt)
and an existing Quarto. Choose an unused output path outside the template.

```sh
python3 -B examples/run_demos.py --quarto "$(command -v quarto)" --work /tmp/wb-publishing-demo
```

The demonstration prepares synthetic diffusion and Euler-convergence figures,
then renders a [lecture](lecture.org), [research presentation](research.org)
and [website](website.org). It also renders a shorter selection of the lecture.
The output contains generated QMD, format checks and publication packages.
The saved notebook cells are inert. A separate preparation step generates the
synthetic figures. For an optional personal style, select a local, compatible
`plot-styles` checkout and its dependencies with `--plot-style-root`.

For a blank research presentation, start with
[research-workbench-template.org](research-workbench-template.org).
See the [publishing guide](../docs/USER_GUIDE.org) for source selection, preset
overrides and the plan, generate and render commands. The
[quarto-comparison starter](../../documentation/examples/quarto-comparison/README.md)
is a direct path for a multi-Markdown report and a paired slide deck.

Project direction by Gunwoo Park. The examples were first prepared on
2026-11-18 and transferred to the reusable template on 2026-11-26.
See [license and tool scope](../NOTICE.md).
