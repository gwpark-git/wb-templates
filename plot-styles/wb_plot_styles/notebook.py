"""Personal plotting style for inline Notebook figures and native widget controls."""
from contextlib import contextmanager
from io import BytesIO

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from . import _preset, style_context


@contextmanager
def notebook_style(*, color_mode="color", overrides=None):
    """Use the Notebook canvas for display while preserving the personal export DPI."""
    config = _preset("personal")["notebook"]
    appearance = {**config["overrides"], **(overrides or {})}
    with style_context(color_mode=color_mode, overrides=appearance) as rendering:
        with mpl.rc_context({"figure.dpi": config["display_dpi"], "figure.constrained_layout.use": True}):
            yield dict(rendering, display_dpi=config["display_dpi"])


def interactive_plot(draw, controls, *, color_mode="color", overrides=None):
    """Display named value widgets above a responsive PNG. draw(ax, **values) adds artists."""
    import ipywidgets as widgets
    from IPython.display import Image, display

    def redraw(**values):
        with notebook_style(color_mode=color_mode, overrides=overrides):
            fig = Figure()
            draw(fig.subplots(), **values)
            # Render the whole canvas at display DPI, independently of export cropping.
            with BytesIO() as data:
                FigureCanvasAgg(fig).print_png(data)
                display(Image(data=data.getvalue(), width=round(fig.get_figwidth() * fig.dpi)))

    output = widgets.interactive_output(redraw, controls)
    layout = widgets.Layout(width="100%", min_width="0", height="auto")
    return widgets.VBox([*controls.values(), output], layout=layout)
