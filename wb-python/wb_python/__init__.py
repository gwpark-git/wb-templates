"""Python SDK for selected workbench interfaces. Importing it opens no connections."""
from .artifacts import ArtifactAccess, ArtifactRegistration
from .contracts import (WIRE_VERSION, RequestReference, RequestSpec, SessionReference,
                        build_request, resolve_session_reference)
from .delegation import ExistingBootstrap
from .errors import WorkbenchError
from .profiles import ProfileAccess
from .receipts import ReceiptLog
from .workbench import Workbench
from .local import LocalTransport
from .templates import TemplateCatalog

__version__ = "0.10.0"
__all__ = ["Workbench", "WorkbenchError", "ProfileAccess", "SessionReference",
           "RequestReference", "RequestSpec", "build_request", "resolve_session_reference",
           "ReceiptLog", "ArtifactAccess", "ArtifactRegistration", "ExistingBootstrap", "WIRE_VERSION",
           "LocalTransport", "TemplateCatalog"]
