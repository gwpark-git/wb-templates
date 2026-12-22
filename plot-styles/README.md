# wb plot-styles

[AI-generated text](#diagram-credit) · Project direction by **Gunwoo Park**

One reusable personal Matplotlib style, with **color** and **monochrome** modes.
Both modes share geometry, typography, line widths and inward ticks. Source
author/year labels belong to provenance, not to style selection.

```python
import matplotlib.pyplot as plt
from wb_plot_styles import style_context

with style_context(color_mode="monochrome") as rendering:
    fig, ax = plt.subplots(figsize=rendering["defaults"]["figsize"])
    ax.plot([0, 1], [0, 1], marker="o", label="A")
    ax.plot([0, 1], [1, 0], marker="s", label="B")
    ax.set(xlabel="x", ylabel="y")
    ax.legend()
    fig.savefig("figure.png", dpi=rendering["defaults"]["dpi"], bbox_inches="tight")
```

`style_context()` defaults to `color_mode="color"` and the common `personal`
style. Color uses authentic batlow colors. Monochrome uses black and cycles
solid, dashed, dash-dot and dotted lines; callers select markers/fills explicitly.
A mode supplies defaults: explicit artist colors/styles still win.
`plot_defaults()` returns size/export defaults. For example,
`style_context(overrides={"markersize": 10}, color_mode="color")` changes marker
size. Caller settings are restored on exit, including after an exception.

The retained common baseline is 6×6 inches, 2.5 pt lines, 15 pt labels/ticks,
inward ticks and batlow .2/.7. The 300 dpi export setting was added explicitly;
it was not recovered from original scripts. This is a reusable default selected
from the researcher's helpers, not a claim that every historical figure matched.

Version 0.2.0 removes author/year selectors and aliases. Earlier scripts that
explicitly selected an edition need migration to the common style plus the
desired color mode and explicit size overrides. Python package/import names stay
`wb-plot-styles` / `wb_plot_styles`. No plotting companion or agent is required.

Install this child with Python 3.10+, NumPy 1.24+, Matplotlib 3.6+ and cmcrameri
1.10+ in the chosen environment. Then, from an independent copy:

```sh
python3 -m pip install .
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python3 examples/render_examples.py --output /tmp/wb-style-demos
```

The output directory must be new. Synthetic examples show both color modes,
vertically merged axes, multiple symbols per legend entry and a matrix legend.
They do not reproduce scientific calculations. For CSV parsing use the separate
`wb-scientific-io` adapter. Data meaning, units, transformations, scales and axis
ranges remain explicit standard Matplotlib/user choices.

[Developer/API](docs/DEVELOPER.org) / [Provenance](provenance.json) /
[Attribution](NOTICE.md) / [MIT license](LICENSE) / [Technical reference](docs/DEVELOPER.org)

Project-owned style and adaptations use the collection MIT grant. The Matplotlib
and cmcrameri notices carry their upstream terms.

Gunwoo Park authored the original scripts and style and directed the reusable adaptation.

[Style/paper and batlow references](REFERENCES.md). The actual checked cmcrameri1.10 MIT notice is retained in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES/cmcrameri-1.10-LICENSE.txt).

## Jupyter Notebook figures and sliders

Use `notebook_style()` for inline plots. The 6.4 × 4 inch canvas has an 8:5
figure ratio and displays at 100 dpi. Export stays at 300 dpi. The axes retain
their scientific aspect unless the author sets one explicitly. Create the
figure and artists inside the context. Keep meaningful explicit colors. The
default line cycle uses the personal Batlow samples at 0.2 and 0.7. For more
ordered curves sample distinct positions with `batlow_colors`. For a continuous
scalar field pass a Matplotlib colormap built from those samples to the artist.

```python
import matplotlib.pyplot as plt
from wb_plot_styles.notebook import notebook_style

with notebook_style():
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [0, 1, 4])
    ax.set(xlabel="Time (s)", ylabel="Signal (a.u.)")
    plt.show()
```

With the optional `notebook` extra and a widget-enabled Notebook, use
`interactive_plot(draw, controls)`. It places native controls above a
width-responsive image and redraws with the same style on each change. The
standard inline Matplotlib backend suffices. The author runs the cell to
display the controls.

```python
import numpy as np
from ipywidgets import IntSlider
from wb_plot_styles.notebook import interactive_plot

def draw(ax, a):
    x = np.linspace(0, 2 * np.pi, 160)
    ax.plot(x, np.sin(a * x))
    ax.set(xlabel="x (rad)", ylabel="sin(a x)", ylim=(-1.1, 1.1))

interactive_plot(draw, {"a": IntSlider(description="a", min=1, max=4, value=1)})
```

Pass `color_mode="monochrome"` for black lines, or
`overrides={"figsize": [5, 4]}` for another canvas. Scrolling enabled on a
cell can limit the entire output to a fixed height. Use Notebook's
*Disable Scrolling for Outputs* on that cell to restore natural height.

## How do I prepare a monochrome figure?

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

[Mermaid source](diagrams/plot-styles.mmd)

## Diagram credit

OpenAI Codex (GPT-6) assisted with the English decision guide and drawing on 22 December 2026. Preserve the component license and the notices for any tools you redistribute. GitHub selects its Mermaid renderer.
