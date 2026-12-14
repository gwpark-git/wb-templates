"""Optional, explicit imports; no task submission, worker or kernel launch."""
from __future__ import annotations

import json
from pathlib import Path

from .policy import PublicationError, digest, no_symlinks, save_json


def import_verified_artifact(client, task_id, artifact_id, destination, *, scientific_review):
    """Caller supplies the existing client and a recorded scientific review locator.

    Client integrity verification establishes bytes, not scientific correctness.
    Only an explicitly selected already-successful artifact is fetched.
    """
    if not isinstance(scientific_review, str) or not scientific_review.strip():
        raise PublicationError("review_required", "Provide the scientific verification record locator.")
    result = client.result(task_id)
    if result.get("state") != "succeeded":
        raise PublicationError("task_not_succeeded", "Only existing completed tasks can supply publication assets.")
    found = [a for a in result["artifacts"] if a["id"] == artifact_id]
    if len(found) != 1:
        raise PublicationError("missing_artifact", "Select one existing artifact ID.")
    raw = client.artifact(task_id, artifact_id)
    if len(raw) != found[0]["bytes"] or digest(raw) != found[0]["sha256"]:
        raise PublicationError("artifact_integrity", "The selected artifact differs from its descriptor.")
    target = no_symlinks(destination)
    if target.exists() or target.with_suffix(target.suffix + ".provenance.json").exists():
        raise PublicationError("output_exists", "Artifact imports preserve existing files.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    save_json(target.with_suffix(target.suffix + ".provenance.json"), {
        "schema": "wb.publication.artifact-import.v1", "task_id": task_id,
        "artifact_id": artifact_id, "sha256": digest(raw), "bytes": len(raw),
        "scientific_review": scientific_review, "upstream_provenance": result.get("provenance", {}),
        "execution": "none", "scientific_validity": "caller-reviewed"})
    return target


def personal_colors():
    """Read optional installed style through its API; never vendor its preset."""
    from matplotlib.colors import to_hex
    import wb_plot_styles
    return {"accent": to_hex(wb_plot_styles.batlow_colors([.2])[0]),
            "highlight": to_hex(wb_plot_styles.batlow_colors([.7])[0]),
            "source": "wb-plot-styles", "version": wb_plot_styles.__version__,
            "color_mode": "color", "positions": [.2, .7]}


def make_reference_pptx(destination, *, appearance=None):
    """Optional python-pptx builder; no source-derived personal preset is copied."""
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    from pptx import Presentation
    from pptx.util import Inches
    target = no_symlinks(destination)
    if target.exists(): raise PublicationError("output_exists", "Keep existing reference presentations.")
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
    raw = io.BytesIO()
    prs.save(raw)
    ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    with zipfile.ZipFile(raw) as source, zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as output:
        for name in source.namelist():
            data = source.read(name)
            if name == "ppt/theme/theme1.xml":
                root = ET.fromstring(data)
                for font in root.findall(f".//{{{ns}}}latin"):
                    font.set("typeface", "DejaVu Sans")
                if appearance:
                    for accent, color in (("accent1", "accent"), ("accent2", "highlight")):
                        node = root.find(f".//{{{ns}}}{accent}/{{{ns}}}srgbClr")
                        if node is not None: node.set("val", appearance[color].lstrip("#"))
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            output.writestr(name, data)
    return target
