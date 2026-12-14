"""Explicit operator registration and opaque, read-only resource access.

Adapters are trusted operator code. Requests cannot register, import or select
filesystem paths. These checks do not isolate a hostile same-UID process.
"""
from __future__ import annotations

import importlib
import inspect
import json
import os
from pathlib import Path, PurePosixPath
import sys

from .contracts import OPERATIONS, ProtocolError, finite_number, object_fields, token
from .storage import encoded, no_links, read_regular, sha

MAX_RESOURCE_BYTES = 16 * 1024 * 1024
MAX_ARTIFACT_BYTES = 1024 * 1024
MAX_ARTIFACTS = 8
POLICY = {"execution": "sandbox", "data_access": "registered-read-only"}


def relative_member(value):
    if type(value) is not str or not value or "\\" in value:
        raise ProtocolError("unsafe_resource", "A resource member must be a canonical relative name.")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or str(path) != value or str(path) == ".":
        raise ProtocolError("unsafe_resource", "Resource members cannot escape their registered root.")
    return value


def normalize_resources(resources):
    if resources is None:
        return {}
    if type(resources) is not dict or len(resources) > 64:
        raise ProtocolError("invalid_configuration", "Resources must be a bounded operator-owned mapping.")
    normalized = {}
    for resource_id, resource in resources.items():
        token(resource_id)
        object_fields(resource, ("kind", "root", "files"), ("sha256",))
        token(resource["kind"])
        if type(resource["root"]) is not str:
            raise ProtocolError("invalid_configuration", "Resource roots belong to the operator configuration.")
        path = no_links(Path(resource["root"]).expanduser().absolute())
        if not path.is_dir():
            raise ProtocolError("resource_unavailable", "A registered resource root is unavailable.")
        files = resource["files"]
        if type(files) is not list or not 1 <= len(files) <= 64:
            raise ProtocolError("invalid_configuration", "A resource needs a bounded explicit member allowlist.")
        files = [relative_member(value) for value in files]
        if len(set(files)) != len(files):
            raise ProtocolError("invalid_configuration", "Resource members must be unique.")
        expected = resource.get("sha256", {})
        if (type(expected) is not dict or set(expected) - set(files)
                or any(type(v) is not str or len(v) != 64 or any(c not in '0123456789abcdef' for c in v)
                       for v in expected.values())):
            raise ProtocolError("invalid_configuration", "Invalid resource hash constraints.")
        normalized[resource_id] = {"kind": resource["kind"], "root": str(path),
                                   "files": files, "sha256": expected}
    return normalized


def manifest_for(adapter_type):
    if not inspect.isclass(adapter_type) or not callable(getattr(adapter_type, "execute", None)):
        raise ProtocolError("invalid_adapter", "Register an importable trusted adapter class.")
    manifest = json.loads(encoded(adapter_type.manifest))
    object_fields(manifest, ("operation", "parameters", "resources", "result_kind", "scientific_scope"))
    token(manifest["operation"])
    if type(manifest["parameters"]) is not dict or type(manifest["resources"]) is not dict:
        raise ProtocolError("invalid_adapter", "Adapter manifests need parameter and resource mappings.")
    for name, rule in manifest["parameters"].items():
        token(name)
        if type(rule) is not dict or rule.get("type") not in ("integer", "number", "enum"):
            raise ProtocolError("invalid_adapter", "Unsupported adapter parameter schema.")
        if rule["type"] in ("integer", "number"):
            if "minimum" not in rule or "maximum" not in rule:
                raise ProtocolError("invalid_adapter", "Numerical adapter parameters need explicit bounds.")
            finite_number(rule["minimum"], minimum=-1e300, maximum=1e300)
            finite_number(rule["maximum"], minimum=rule["minimum"], maximum=1e300)
        elif (type(rule.get("values")) is not list or not 1 <= len(rule["values"]) <= 32
              or any(type(item) not in (str, int, bool) for item in rule["values"])):
            raise ProtocolError("invalid_adapter", "Enum adapter parameters need bounded plain choices.")
    for alias, required in manifest["resources"].items():
        token(alias)
        object_fields(required, ("kind", "files"))
        token(required["kind"])
        if type(required["files"]) is not list or not required["files"]:
            raise ProtocolError("invalid_adapter", "Adapter resource members must be explicit.")
        for name in required["files"]:
            relative_member(name)
    return manifest


def registrations(adapter_types):
    entries = {}
    for adapter_type in adapter_types:
        manifest = manifest_for(adapter_type)
        operation = manifest["operation"]
        module_name, class_name = adapter_type.__module__, adapter_type.__name__
        if (module_name == "__main__" or adapter_type.__qualname__ != class_name
                or operation in entries or operation in OPERATIONS):
            raise ProtocolError("invalid_adapter", "Adapter registrations need unique importable top-level classes.")
        module_file = no_links(Path(inspect.getfile(adapter_type)).absolute())
        module_root = module_file.parents[len(module_name.split('.')) - 1]
        support = {str(no_links(p)): sha(read_regular(p, MAX_RESOURCE_BYTES))
                   for p in sorted(module_file.parent.glob("*.py"))}
        entries[operation] = {"module": module_name, "class": class_name,
                              "module_root": str(module_root), "module_file": str(module_file),
                              "source_sha256": sha(read_regular(module_file, MAX_RESOURCE_BYTES)),
                              "support_sha256": support, "manifest": manifest}
    return entries


def load_registration(entry):
    source = no_links(Path(entry["module_file"]))
    if sha(read_regular(source, MAX_RESOURCE_BYTES)) != entry["source_sha256"]:
        raise ProtocolError("adapter_integrity_error", "Registered adapter source changed after submission.")
    for name, expected in entry["support_sha256"].items():
        path = no_links(Path(name))
        if sha(read_regular(path, MAX_RESOURCE_BYTES)) != expected:
            raise ProtocolError("adapter_integrity_error", "Registered adapter support source changed after submission.")
    root = no_links(Path(entry["module_root"]))
    sys.path.insert(0, str(root))
    module = importlib.import_module(entry["module"])
    if no_links(Path(module.__file__)) != source:
        raise ProtocolError("adapter_integrity_error", "Adapter import resolved to another source edition.")
    adapter_type = getattr(module, entry["class"])
    if manifest_for(adapter_type) != entry["manifest"]:
        raise ProtocolError("adapter_integrity_error", "Registered adapter manifest changed after submission.")
    return adapter_type()


def validate_registered_task(value, entries, resources, allowed_operations):
    operation = value["operation"]
    if operation not in entries or operation not in allowed_operations:
        raise ProtocolError("permission_denied", "The operator has not enabled this registered capability.")
    if value["policy"] != POLICY:
        raise ProtocolError("permission_denied", "Adapters require explicit sandbox/registered-read-only policy.")
    manifest = entries[operation]["manifest"]
    parameters = value["parameters"]
    object_fields(parameters, tuple(manifest["parameters"]))
    for name, rule in manifest["parameters"].items():
        item = parameters[name]
        kind = rule["type"]
        if kind in ("integer", "number"):
            if kind == "integer" and type(item) is not int:
                raise ProtocolError("invalid_parameter", "An adapter parameter requires an integer.")
            finite_number(item, minimum=rule["minimum"], maximum=rule["maximum"])
        elif kind == "enum":
            if not any(type(item) is type(choice) and item == choice for choice in rule["values"]):
                raise ProtocolError("invalid_parameter", "An adapter parameter is outside its declared choices.")
        else:
            raise ProtocolError("invalid_adapter", "Unsupported adapter parameter schema.")
    object_fields(value.get("inputs"), ("resources",))
    references = value["inputs"]["resources"]
    object_fields(references, tuple(manifest["resources"]))
    for alias, required in manifest["resources"].items():
        resource_id = token(references[alias])
        configured = resources.get(resource_id)
        if configured is None:
            raise ProtocolError("resource_unavailable", "An input resource ID has not been configured by the operator.")
        if configured["kind"] != required["kind"] or not set(required["files"]) <= set(configured["files"]):
            raise ProtocolError("permission_denied", "The registered resource does not satisfy this adapter's declared scope.")


class AdapterContext:
    """Only read-only registered bytes and bounded progress are exposed to adapters."""
    def __init__(self, references, resources, report_progress):
        self.references = references
        self.resources = resources
        self.report_progress = report_progress
        self.reads = {}

    def read_bytes(self, alias, member):
        member = relative_member(member)
        if alias not in self.references:
            raise ProtocolError("permission_denied", "This resource alias was not declared in the task.")
        resource_id = self.references[alias]
        resource = self.resources[resource_id]
        if member not in resource["files"]:
            raise ProtocolError("permission_denied", "The resource member is outside the operator allowlist.")
        path = no_links(Path(resource["root"]) / member)
        data = read_regular(path, MAX_RESOURCE_BYTES, unavailable="resource_unavailable")
        actual = sha(data)
        expected = resource["sha256"].get(member)
        if expected is not None and actual != expected:
            raise ProtocolError("resource_integrity_error", "A registered resource differs from its expected hash.")
        self.reads[f"{resource_id}:{member}"] = {"kind": resource["kind"], "bytes": len(data), "sha256": actual}
        return data

    def read_json(self, alias, member):
        data = self.read_bytes(alias, member)
        try:
            return json.loads(data)
        except (ValueError, UnicodeError):
            raise ProtocolError("invalid_resource", "An approved resource is not valid JSON.") from None

    def progress(self, fraction):
        finite_number(fraction, minimum=0, maximum=0.99)
        self.report_progress(fraction)


def validate_payloads(result, payloads):
    try:
        if len(encoded(result)) > MAX_ARTIFACT_BYTES:
            raise ValueError
        if type(payloads) is not list or not 1 <= len(payloads) <= MAX_ARTIFACTS:
            raise ValueError
        identifiers = set()
        for item in payloads:
            if type(item) not in (tuple, list) or len(item) != 3:
                raise ValueError
            artifact_id, media_type, data = item
            token(artifact_id)
            if artifact_id in identifiers or media_type not in {
                "application/json", "application/octet-stream", "text/plain", "text/x-python", "image/png"}:
                raise ValueError
            identifiers.add(artifact_id)
            if type(data) is not bytes or len(data) > MAX_ARTIFACT_BYTES:
                raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise ProtocolError("invalid_adapter_output", "Adapter results/artifacts violate finite output bounds.") from None
    return result, payloads
