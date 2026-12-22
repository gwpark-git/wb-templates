"""Mode-safe documentation planning; scientific-publishing owns rendering."""
__version__ = "1.1.0"

from .engine import DocumentationError, verification_gate

__all__ = ["DocumentationError", "verification_gate", "__version__"]
