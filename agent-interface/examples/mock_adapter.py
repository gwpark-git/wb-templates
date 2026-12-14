"""Explicit trusted wrapper around the unrelated mock_science package."""
import json

import mock_science


class MockScaleAdapter:
    manifest = {
        "operation": "mock_scale",
        "parameters": {"factor": {"type": "number", "minimum": -100, "maximum": 100,
                                   "unit": "dimensionless", "default": 2}},
        "resources": {"baseline": {"kind": "mock-scalar", "files": ["value.json"]}},
        "result_kind": "mock-scaled-scalar.v1",
        "scientific_scope": "Unrelated toy package registration example; no physical-model claim.",
    }

    def execute(self, parameters, context):
        value = context.read_json("baseline", "value.json")["value"]
        if type(value) not in (int, float):
            raise ValueError("Invalid mock scalar")
        result = {"scaled": mock_science.scale(value, parameters["factor"]),
                  "independent_package_version": mock_science.__version__}
        return result, [("scaled_result", "application/json", json.dumps(result, allow_nan=False).encode())]


class InvalidOutputAdapter:
    """Fault fixture used only to verify the common artifact boundary."""
    manifest = {
        "operation": "invalid_output",
        "parameters": {"fault": {"type": "enum", "values": ["duplicate", "oversize", "nonfinite"]}},
        "resources": {},
        "result_kind": "fault-fixture",
        "scientific_scope": "Test-only deliberately invalid adapter output.",
    }

    def execute(self, parameters, context):
        fault = parameters["fault"]
        if fault == "duplicate":
            return {}, [("same", "text/plain", b"a"), ("same", "text/plain", b"b")]
        if fault == "oversize":
            return {}, [("large", "text/plain", b"x" * (1024 * 1024 + 1))]
        return {"value": float("nan")}, [("small", "text/plain", b"x")]
