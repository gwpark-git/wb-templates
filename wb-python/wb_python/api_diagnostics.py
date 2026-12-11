"""Structured, payload-free diagnostics for the interactive API runtime."""

from contextlib import contextmanager
import errno
import json

from .errors import WorkbenchError


class ApiError(WorkbenchError):
    def __init__(self, code, message, *, operation, resource=None, cause=None,
                 recovery="continue", action=None, acceptance_unknown=False):
        super().__init__(code, message, acceptance_unknown=acceptance_unknown)
        self.operation = operation
        self.resource = resource
        self.cause = cause
        self.recovery = recovery
        self.action = action

    def as_dict(self):
        return {**super().as_dict(), "operation": self.operation, "resource": self.resource,
                "cause": self.cause, "recovery": self.recovery, "action": self.action}


def cause_of(error):
    if isinstance(error, json.JSONDecodeError):
        return f"invalid JSON at line {error.lineno}, column {error.colno}"
    if isinstance(error, UnicodeError):
        return "invalid text encoding"
    if isinstance(error, OSError) and error.errno in errno.errorcode:
        return errno.errorcode[error.errno]
    return type(error).__name__


def diagnose(error, operation, resource=None, *, recovery="continue", action=None):
    if isinstance(error, ApiError):
        return error
    if isinstance(error, WorkbenchError):
        return ApiError(error.code, error.message, operation=operation, resource=resource,
                        cause=errno.errorcode.get(getattr(error, "io_errno", None)),
                        recovery=recovery, action=action,
                        acceptance_unknown=error.acceptance_unknown)
    return ApiError("local_operation_failed", "The operation could not complete.",
                    operation=operation, resource=resource, cause=cause_of(error),
                    recovery=recovery, action=action)


@contextmanager
def operation(name, resource=None, *, recovery="continue", action=None):
    try:
        yield
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise diagnose(error, name, resource, recovery=recovery, action=action) from None
