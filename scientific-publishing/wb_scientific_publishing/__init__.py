"""Org-first scientific publishing; execution and deployment stay explicit."""

__version__ = "0.4.0"

from .pipeline import inspect_source, create_plan, generate, render, validate
from .policy import PublicationError, Scope
from .handoff import capture_completed_task

__all__ = ["PublicationError", "Scope", "inspect_source", "create_plan", "generate", "render", "validate", "capture_completed_task"]
