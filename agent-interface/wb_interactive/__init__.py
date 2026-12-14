"""Client-neutral task lifecycle; no Jupyter, agent-provider or model dependency.

"""
from .client import LocalClient
from .contracts import ProtocolError, validate_plot_recipe, apply_plot_recipe

__version__ = "0.2.0"
__all__ = ["LocalClient", "ProtocolError", "validate_plot_recipe", "apply_plot_recipe"]
