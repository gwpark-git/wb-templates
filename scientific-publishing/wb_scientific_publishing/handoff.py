"""Explicit completed-task/figure capture, independent of a notebook backend."""
from __future__ import annotations

import io
import json
from pathlib import Path, PurePosixPath
import re

from .policy import PublicationError, Scope, canonical, digest, no_symlinks, save_json

SCHEMA = "wb.publication.handoff.v1"
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
MIME_SUFFIX = {"application/json": ".json", "image/png": ".png", "text/plain": ".txt"}
NATIVE_CONTEXT = ("schema", "inspection_only", "new_solver_run", "limitations", "physical_alignment",
                  "validation", "units", "pressure_field_available", "coordinate_interpretation",
                  "auxiliary_interpretation")


def _native_context(value):
    return {key: value[key] for key in NATIVE_CONTEXT if key in value} if isinstance(value, dict) else {}


def _token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise PublicationError("invalid_identifier", "Use a short identifier, never a path or command.")
    return value


def _text(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 2000
            or any(c in value for c in "\n\r\x00") or any(s in value for s in ("[[", "{{<", "{{%"))):
        raise PublicationError("invalid_capture_text", "Use nonempty single-line review/caption text without directives.")
    return value


def _review(value):
    if not isinstance(value, dict) or set(value) != {"record", "statement", "limitations", "data_kind"}:
        raise PublicationError("review_required", "Review needs record, statement, limitations and data_kind.")
    _text(value["record"])
    _text(value["statement"])
    if not isinstance(value["limitations"], list) or len(value["limitations"]) > 32:
        raise PublicationError("review_required", "Supply a finite list of scientific limitations.")
    for item in value["limitations"]: _text(item)
    if value["data_kind"] not in ("synthetic", "private-research", "public"):
        raise PublicationError("review_required", "Label the data synthetic, private-research or public.")
    return value


def _snapshot(result, task_id):
    try:
        # Serialize to finite JSON now, detaching from the caller's live objects.
        raw = canonical(result).encode()
        if len(raw) > 2 * 1024 * 1024: raise ValueError()
        if result["schema"] != "wb.interactive.result.v1" or result["task_id"] != task_id:
            raise ValueError()
        if result["state"] != "succeeded":
            raise PublicationError("task_not_succeeded", "Capture an already completed successful task; publication never waits or starts it.")
        if result.get("execution", {}).get("generated_code_executed") is not False:
            raise PublicationError("unverified_execution", "The completed task must record generated-code nonexecution.")
        operation = _token(result["provenance"]["operation"])
        artifacts = result["artifacts"]
        if not isinstance(artifacts, list) or len(artifacts) > 8: raise ValueError()
        if len({a["id"] for a in artifacts}) != len(artifacts): raise ValueError()
        for artifact in artifacts:
            _token(artifact["id"])
            if (type(artifact["bytes"]) is not int or not 0 <= artifact["bytes"] <= 1_048_576
                    or not re.fullmatch(r"[0-9a-f]{64}", artifact["sha256"])): raise ValueError()
        # Task logs are deliberately omitted; native data/provenance stay intact.
        fields = ("schema", "task_id", "state", "result", "validation", "execution", "output_approval", "provenance")
        snapshot = {key: result[key] for key in fields if key in result}
        return json.loads(canonical(snapshot)), operation
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, PublicationError): raise
        raise PublicationError("invalid_result", "The client returned an unsupported completed-result envelope.") from error


def capture_completed_task(client, task_id, output, *, artifact_ids=(), figures=(), review,
                           file_scope=None, protected_roots=()):
    """Freeze selected completed evidence and trusted caller-created figures.

    Only result()/artifact() are called. Figure objects originate in caller code,
    never in a document or received Python proposal. Plotting is already done;
    savefig exports its current artists without rerunning notebook/source cells.
    Saved figures use an explicit file_scope. Review is a caller attestation,
    not an authenticated approval or a scientific-validity certificate.
    """
    _token(task_id)
    review = _review(review)
    if not isinstance(artifact_ids, (tuple, list)) or not isinstance(figures, (tuple, list)):
        raise PublicationError("invalid_selection", "Artifacts and figures must be explicit lists or tuples.")
    for identifier in artifact_ids: _token(identifier)
    artifact_ids, figures = list(artifact_ids), list(figures)
    if len(set(artifact_ids)) != len(artifact_ids) or len(artifact_ids) > 8 or len(figures) > 8:
        raise PublicationError("invalid_selection", "Select unique artifacts and at most eight figures.")
    roots = list(protected_roots) + (list(file_scope.roots) if file_scope else [])
    output = Scope(roots).output_path(output) if roots else no_symlinks(output)
    if output.exists():
        raise PublicationError("output_exists", "Use a new capture directory to preserve earlier evidence.")
    result = client.result(task_id)
    snapshot, operation = _snapshot(result, task_id)
    known = {a["id"]: a for a in result["artifacts"]}
    payloads, artifacts, figure_records = {}, [], []
    for identifier in artifact_ids:
        if identifier not in known:
            raise PublicationError("missing_artifact", "The completed task does not contain a selected artifact.")
        descriptor = known[identifier]
        suffix = MIME_SUFFIX.get(descriptor["media_type"])
        if suffix is None:
            raise PublicationError("unsupported_artifact", "Capture JSON, PNG or plain text; returned Python is never adopted automatically.")
        raw = client.artifact(task_id, identifier)
        if not isinstance(raw, bytes) or len(raw) != descriptor["bytes"] or digest(raw) != descriptor["sha256"]:
            raise PublicationError("artifact_integrity", "Selected artifact bytes do not match their descriptor.")
        member = "artifacts/" + identifier + suffix
        payloads[member] = raw
        artifacts.append({**descriptor, "member": member})
    identifiers = set()
    for entry in figures:
        if (not isinstance(entry, dict) or set(entry) not in (
                {"id", "figure", "caption"}, {"id", "path", "caption"})):
            raise PublicationError("invalid_figure", "Each figure needs id, caption and one figure object or scoped path.")
        identifier, caption = _token(entry["id"]), _text(entry["caption"])
        if identifier in identifiers:
            raise PublicationError("invalid_selection", "Figure identifiers must be unique.")
        identifiers.add(identifier)
        if "figure" in entry:
            from matplotlib.figure import Figure
            figure = entry["figure"]
            if not isinstance(figure, Figure):
                raise PublicationError("invalid_figure", "Provide a trusted caller-held Matplotlib Figure.")
            if figure.get_figwidth() * figure.get_figheight() * 300 ** 2 > 36_000_000:
                raise PublicationError("figure_too_large", "Choose a bounded raster export size.")
            stream = io.BytesIO()
            figure.savefig(stream, format="png", dpi=300, bbox_inches="tight",
                           metadata={"Software": "wb-scientific-publishing"})
            raw, suffix, origin = stream.getvalue(), ".png", "caller-held-matplotlib"
        else:
            if file_scope is None:
                raise PublicationError("missing_scope", "Saved figures require explicitly selected source roots.")
            path = file_scope.path(entry["path"])
            suffix = path.suffix.lower()
            if suffix not in (".png", ".jpg", ".jpeg", ".svg"):
                raise PublicationError("invalid_figure", "Use a static PNG, JPEG or SVG figure.")
            raw, origin = file_scope.read(path, 16 * 1024 * 1024), file_scope.identify(path)
            if suffix == ".svg":
                from .pipeline import _check_svg
                _check_svg(raw)
        if len(raw) > 16 * 1024 * 1024:
            raise PublicationError("figure_too_large", "A captured figure exceeds 16MiB.")
        member = "figures/" + identifier + suffix
        payloads[member] = raw
        figure_records.append({"id": identifier, "member": member, "caption": caption,
                               "origin": origin, "task_binding": "caller-attested, not automatically inferred"})
    payloads["task-result.json"] = (canonical(snapshot) + "\n").encode()
    payloads["review.json"] = (canonical(review) + "\n").encode()
    if sum(len(value) for value in payloads.values()) > 32 * 1024 * 1024:
        raise PublicationError("capture_too_large", "The explicit capture exceeds 32MiB.")
    manifest = {"schema": SCHEMA, "task_id": task_id, "operation": operation,
        "native_context": _native_context(snapshot["result"]),
        "upstream_provenance": snapshot["provenance"], "upstream_execution": snapshot.get("execution"),
        "upstream_output_approval": snapshot.get("output_approval", "not-recorded"),
        "review": review, "artifacts": artifacts, "figures": figure_records,
        "members": [{"path": member, "sha256": digest(raw), "bytes": len(raw)} for member, raw in sorted(payloads.items())],
        "publication_execution": "disabled", "deployment": "none"}
    manifest["capture_sha256"] = digest(canonical(manifest))
    output.mkdir(parents=True)
    for member, raw in payloads.items():
        target = output / member
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    save_json(output / "handoff.json", manifest)
    lines = [f"#+title: Completed {operation.replace('_', ' ')} task", "#+language: en", "* WB_PUBLISH :noexport:",
             "- application :: research-presentation", "- outputs :: revealjs, pptx", "- handoffs :: handoff.json",
             "- execution :: disabled", "- deployment :: none", "* Evidence and limitations",
             f"Data kind: {review['data_kind']}. Task operation: ={operation}=.",
             "", review["statement"], "", *["- " + item for item in review["limitations"]]]
    if manifest["native_context"]:
        lines += ["", "Native scope fields are retained without reinterpretation:", "#+begin_example",
                  json.dumps(manifest["native_context"], ensure_ascii=False, indent=2), "#+end_example"]
    for figure in figure_records:
        lines += ["", "* Figure " + figure["id"], "#+caption: " + figure["caption"], "[[file:" + figure["member"] + "]]", ""]
    lines += ["", "* Source evidence", "Selected task artifacts are available for separate inspection."]
    for artifact in artifacts:
        # PNG artifacts can be added to a figure section by the researcher.
        if artifact["media_type"] == "application/json":
            lines.append("- [[file:" + artifact["member"] + "][" + artifact["id"] + "]]")
    (output / "publication.org").write_text("\n".join(lines) + "\n")
    return output


def read_handoff(path, scope):
    """Validate exactly the declared members; never crawl or connect to a task."""
    path = scope.path(path)
    raw = scope.read(path, 2 * 1024 * 1024)
    try:
        manifest = json.loads(raw)
        if manifest["schema"] != SCHEMA or manifest["publication_execution"] != "disabled" or manifest["deployment"] != "none":
            raise ValueError()
        if digest(canonical({k:v for k,v in manifest.items() if k != "capture_sha256"})) != manifest["capture_sha256"]:
            raise PublicationError("handoff_changed", "The capture manifest changed after its evidence was recorded.")
        _token(manifest["task_id"])
        _review(manifest["review"])
        members = manifest["members"]
        if not isinstance(members, list) or not 2 <= len(members) <= 18: raise ValueError()
        if len({m["path"] for m in members}) != len(members): raise ValueError()
        records = [{"id": scope.identify(path), "sha256": digest(raw), "kind": "interactive-handoff"}]
        payloads = {}
        for member in members:
            name = member["path"]
            if (type(member["bytes"]) is not int or not 0 <= member["bytes"] <= 16 * 1024 * 1024
                    or not re.fullmatch(r"[0-9a-f]{64}", member["sha256"])): raise ValueError()
            pure = PurePosixPath(name)
            if (pure.is_absolute() or ".." in pure.parts or str(pure) != name
                    or "\\" in name or len(pure.parts) > 2):
                raise PublicationError("invalid_handoff_path", "Capture members must be canonical relative file names.")
            if not (name in ("task-result.json", "review.json") or re.fullmatch(
                    r"(artifacts|figures)/[A-Za-z][A-Za-z0-9_-]{0,63}\.(json|txt|png|jpg|jpeg|svg)", name)):
                raise PublicationError("invalid_handoff_path", "Unexpected capture member name.")
            candidate = scope.path(path.parent / name)
            data = scope.read(candidate, 16 * 1024 * 1024)
            if len(data) != member["bytes"] or digest(data) != member["sha256"]:
                raise PublicationError("handoff_changed", "A captured result, review or figure changed; recapture or revise the source.")
            payloads[name] = data
            records.append({"id": scope.identify(candidate), "sha256": digest(data), "kind": "interactive-evidence"})
        if sum(len(v) for v in payloads.values()) > 32 * 1024 * 1024: raise ValueError()
        snapshot = json.loads(payloads["task-result.json"])
        # Snapshot has deliberately selected artifact descriptors, not task logs.
        reconstructed = dict(snapshot, artifacts=manifest["artifacts"])
        _, operation = _snapshot(reconstructed, manifest["task_id"])
        if (operation != manifest["operation"] or json.loads(payloads["review.json"]) != manifest["review"]
                or snapshot["provenance"] != manifest["upstream_provenance"]
                or snapshot.get("execution") != manifest["upstream_execution"]
                or snapshot.get("output_approval", "not-recorded") != manifest["upstream_output_approval"]
                or _native_context(snapshot["result"]) != manifest["native_context"]):
            raise ValueError()
        for artifact in manifest["artifacts"]:
            suffix = MIME_SUFFIX.get(artifact["media_type"])
            if (not suffix or artifact["member"] != "artifacts/" + artifact["id"] + suffix
                    or artifact["member"] not in payloads or len(payloads[artifact["member"]]) != artifact["bytes"]
                    or digest(payloads[artifact["member"]]) != artifact["sha256"]): raise ValueError()
        if not isinstance(manifest["figures"], list) or len(manifest["figures"]) > 8: raise ValueError()
        if len({f["id"] for f in manifest["figures"]}) != len(manifest["figures"]): raise ValueError()
        for figure in manifest["figures"]:
            _token(figure["id"])
            _text(figure["caption"])
            if (figure["member"] not in payloads or not re.fullmatch(
                    r"figures/" + re.escape(figure["id"]) + r"\.(png|jpg|jpeg|svg)", figure["member"])): raise ValueError()
        summary = {k:v for k,v in manifest.items() if k not in ("members",)}
        summary["source"] = scope.identify(path)
        summary["sha256"] = digest(raw)
        return summary, records
    except (KeyError, TypeError, ValueError, UnicodeError) as error:
        if isinstance(error, PublicationError): raise
        raise PublicationError("invalid_handoff", "Unsupported or inconsistent completed-task capture.") from error
