"""Static preview and archive helpers; these never invoke Quarto computation."""
from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import zipfile

from .policy import PublicationError, no_symlinks, digest, save_json


def seal_inputs(package):
    package = no_symlinks(package)
    manifest = json.loads((package / "publication-manifest.json").read_text())
    project = package / "project"
    manifest["generated_inputs"] = {p.relative_to(project).as_posix(): digest(p.read_bytes())
        for p in sorted(project.rglob("*")) if p.is_file()}
    save_json(package / "publication-manifest.json", manifest)


def attach_presentation(website, presentation):
    """Bundle the selected rendered presentation with a website before rendering."""
    website, presentation = no_symlinks(website), no_symlinks(presentation)
    manifest = json.loads((website / "publication-manifest.json").read_text())
    upstream = json.loads((presentation / "publication-manifest.json").read_text())
    report = json.loads((presentation / "validation.json").read_text())
    if (manifest["settings"]["application"] != "research-website" or manifest["rendered"]
            or report["status"] != "PASS" or "slides.html" not in upstream["rendered"]):
        raise PublicationError("invalid_attachment", "Attach a validated presentation before website rendering.")
    target = website / "project/presentations/research"
    if target.exists(): raise PublicationError("output_exists", "The presentation attachment already exists.")
    plan = json.loads((presentation / "publication-plan.json").read_text())
    selected = {"slides.html", "source-map.html"}
    for section in plan["sections"]:
        from .pandoc import walk
        selected.update(node["c"][-1][0] for node in walk(section["blocks"]) if node.get("t") == "Image")
    for interaction in plan["interactions"]:
        selected.update("assets/" + interaction[key] for key in ("html", "static"))
    output_checks = {item["path"]: item["sha256"] for item in report["outputs"]}
    records = []
    for member in sorted(selected):
        source = no_symlinks(presentation / "project" / member)
        raw = source.read_bytes()
        expected = output_checks.get(member, upstream["generated_inputs"].get(member))
        if digest(raw) != expected:
            raise PublicationError("attachment_changed", "A presentation attachment changed after validation.")
        path = target / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        records.append({"path": path.relative_to(website / "project").as_posix(), "sha256": digest(raw)})
    index = website / "project/index.qmd"
    index.write_text(index.read_text() + "\n\n[Related research presentation](presentations/research/slides.html)\n")
    config = json.loads((website / "project/_quarto.yml").read_text())
    config["project"]["resources"].append("presentations/**")
    (website / "project/_quarto.yml").write_text(json.dumps(config, indent=2))
    manifest["attachments"] = {"presentation_content_sha256": upstream["content_sha256"], "files": records}
    save_json(website / "publication-manifest.json", manifest)
    seal_inputs(website)


def archive_package(package, destination):
    package, target = no_symlinks(package), no_symlinks(destination)
    if target.is_relative_to(package) or target.exists():
        raise PublicationError("invalid_archive", "Use a new archive path outside the package.")
    report = json.loads((package / "validation.json").read_text())
    if report["status"] != "PASS":
        raise PublicationError("validation_required", "Validate a rendered package before archiving.")
    members = []
    for path in sorted(package.rglob("*")):
        no_symlinks(path)
        member = path.relative_to(package)
        if any(part in (".cache", ".quarto") for part in member.parts): continue
        if path.is_file(): members.append((path, member.as_posix()))
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:
        for path, member in members:
            info = zipfile.ZipInfo(member, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
    return target


def serve(package, *, host="127.0.0.1", port=8000):
    package = no_symlinks(package)
    project = package / "project"
    root = project / "_site" if (project / "_site").is_dir() else project
    # The request handler blocks filesystem links and traversal as well as
    # exposing only the intended static output, never source roots.
    class StaticHandler(SimpleHTTPRequestHandler):
        def translate_path(self, path):
            translated = no_symlinks(super().translate_path(path))
            if not translated.is_relative_to(root):
                return str(root / "__unavailable__")
            return str(translated)
    server = ThreadingHTTPServer((host, port), partial(StaticHandler, directory=str(root)))
    print(f"Static preview: http://{host}:{server.server_port}/ (Ctrl-C stops it)", flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
