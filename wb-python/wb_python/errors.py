"""Bounded public errors: no raw helper/native exceptions or private paths."""


class WorkbenchError(ValueError):
    def __init__(self, code, message, *, acceptance_unknown=False):
        self.code = code
        self.message = message
        self.acceptance_unknown = acceptance_unknown
        super().__init__(message)

    def as_dict(self):
        result = {"code": self.code, "message": self.message,
                  "acceptance_unknown": self.acceptance_unknown}
        if hasattr(self, "reference"):
            result["reference"] = self.reference
        return result


def require(condition, code, message):
    if not condition:
        raise WorkbenchError(code, message)
