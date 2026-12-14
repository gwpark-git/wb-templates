"""Strict JSON contracts and explicit, in-memory trusted recipe application."""
from __future__ import annotations

import json
import math
import re

TASK_SCHEMA = "wb.interactive.task.v1"
RESULT_SCHEMA = "wb.interactive.result.v1"
RECIPE_SCHEMA = "wb.interactive.plot-recipe.v1"
OPERATIONS = frozenset({"integrate_decay", "plot_recipe"})
MODES = ("color", "monochrome")
MAX_REQUEST_BYTES = 16_384
MAX_STEPS = 10_000_000
MAX_ROWS = 1_000_000
TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")


class ProtocolError(ValueError):
    """A bounded code/message envelope; exception details are never serialized."""
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)

    def as_dict(self):
        return {"code": self.code, "message": self.message}


def fail(code, message):
    raise ProtocolError(code, message)


def object_fields(value, required, optional=()):
    if type(value) is not dict or set(value) - set(required) - set(optional) or set(required) - set(value):
        fail("invalid_contract", "Object fields do not match the supported contract.")


def token(value):
    if type(value) is not str or TOKEN.fullmatch(value) is None:
        fail("invalid_identifier", "Identifiers must be short plain tokens; paths and URLs are not accepted.")
    return value


def finite_number(value, *, minimum, maximum, strict_minimum=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        fail("invalid_parameter", "A finite bounded number is required.")
    if value < minimum or value > maximum or strict_minimum and value == minimum:
        fail("invalid_parameter", "A numerical parameter is outside its supported range.")
    return value


def metadata(value):
    object_fields(value, ("dataset_id", "columns"))
    token(value["dataset_id"])
    columns = value["columns"]
    if (type(columns) is not list or not 1 <= len(columns) <= 64
            or any(type(column) is not str for column in columns)
            or len(set(columns)) != len(columns)):
        fail("invalid_metadata", "Metadata needs one to 64 unique column identifiers.")
    for column in columns:
        token(column)
    return value


def validate_task(value, allowed_operations=OPERATIONS, *, adapter_entries=None, resources=None):
    try:
        raw = json.dumps(value, allow_nan=False, ensure_ascii=True).encode()
        value = json.loads(raw)
    except (ValueError, TypeError, OverflowError):
        fail("invalid_contract", "Task requests must contain finite JSON data only.")
    if len(raw) > MAX_REQUEST_BYTES:
        fail("request_too_large", "Task metadata exceeds the request size bound.")
    object_fields(value, ("operation", "parameters", "policy"), ("schema", "inputs"))
    if value.get("schema", TASK_SCHEMA) != TASK_SCHEMA:
        fail("unsupported_schema", "Unsupported task schema.")
    operation = value["operation"]
    adapter_entries = adapter_entries or {}
    if type(operation) is not str or operation not in OPERATIONS | set(adapter_entries):
        fail("unsupported_operation", "Only declared synthetic computation or recipe generation is supported.")
    if operation not in allowed_operations:
        fail("permission_denied", "The operator has not enabled this capability.")
    parameters = value["parameters"]
    policy = value["policy"]
    object_fields(policy, ("execution", "data_access"))
    if operation in adapter_entries:
        from .adapters import validate_registered_task
        validate_registered_task(value, adapter_entries, resources or {}, allowed_operations)
        return {"schema": TASK_SCHEMA, **value}
    if operation == "integrate_decay":
        if policy != {"execution": "sandbox", "data_access": "synthetic"}:
            fail("permission_denied", "Synthetic computation requires the explicit sandbox/synthetic policy.")
        if "inputs" in value:
            fail("permission_denied", "Synthetic computation accepts no input data or file references.")
        object_fields(parameters, ("rate", "upper", "steps"))
        finite_number(parameters["rate"], minimum=0, maximum=1000)
        finite_number(parameters["upper"], minimum=0, maximum=1000, strict_minimum=True)
        if type(parameters["steps"]) is not int or not 2 <= parameters["steps"] <= MAX_STEPS:
            fail("invalid_parameter", "Integration steps must be an integer from two to ten million.")
    else:
        if policy != {"execution": "generate-only", "data_access": "metadata-only"}:
            fail("permission_denied", "Recipe generation requires the explicit generate-only/metadata-only policy.")
        if "inputs" not in value:
            fail("invalid_metadata", "Recipe generation requires approved column metadata.")
        info = metadata(value["inputs"])
        object_fields(parameters, ("x", "y", "color_mode"))
        token(parameters["x"])
        token(parameters["y"])
        if parameters["x"] not in info["columns"] or parameters["y"] not in info["columns"]:
            fail("invalid_metadata", "The recipe must reference approved metadata columns.")
        if parameters["color_mode"] not in MODES:
            fail("invalid_parameter", "Color mode must be color or monochrome.")
    return {"schema": TASK_SCHEMA, **value}


def validate_plot_recipe(recipe, approved_metadata):
    """Validate an inert plot selection against host-owned, approved metadata."""
    object_fields(recipe, ("schema", "operation", "dataset_id", "x", "y", "color_mode"))
    info = metadata(approved_metadata)
    if recipe["schema"] != RECIPE_SCHEMA or recipe["operation"] != "plot":
        fail("unsupported_recipe", "Only the bounded plot-selection recipe is supported.")
    for name in ("dataset_id", "x", "y"):
        token(recipe[name])
    if (recipe["dataset_id"] != info["dataset_id"] or recipe["x"] not in info["columns"]
            or recipe["y"] not in info["columns"]):
        fail("permission_denied", "Recipe references are not bound to the approved dataset metadata.")
    if recipe["color_mode"] not in MODES:
        fail("invalid_parameter", "Color mode must be color or monochrome.")
    return dict(recipe)


def apply_plot_recipe(recipe, datasets, *, approved=False):
    """Select in-memory values after explicit host approval; never eval or persist.

    The caller is the trusted execution component and owns the datasets. Approval
    is a per-call decision, not a credential or a grant to execute Python text.
    """
    if approved is not True:
        fail("approval_required", "Explicit trusted-side approval is required to apply a recipe.")
    if type(datasets) is not dict:
        fail("invalid_data", "Trusted datasets must be an in-memory mapping.")
    object_fields(recipe, ("schema", "operation", "dataset_id", "x", "y", "color_mode"))
    dataset_id = token(recipe["dataset_id"])
    if dataset_id not in datasets or type(datasets[dataset_id]) is not dict:
        fail("invalid_data", "The approved dataset is unavailable.")
    data = datasets[dataset_id]
    validate_plot_recipe(recipe, {"dataset_id": dataset_id, "columns": list(data)})
    try:
        x, y = list(data[recipe["x"]]), list(data[recipe["y"]])
    except (TypeError, KeyError):
        fail("invalid_data", "Selected data columns must be numeric sequences.")
    if not x or len(x) != len(y) or len(x) > MAX_ROWS:
        fail("invalid_data", "Selected columns must have matching bounded nonzero lengths.")
    for value in x + y:
        finite_number(value, minimum=-1e300, maximum=1e300)
    return {"x": x, "y": y, "color_mode": recipe["color_mode"]}
