"""Explicit-input documentation orchestration using Python's standard library.

Static discovery/planning/review do not import a publisher or start subprocesses.
The optional publication adapter imports the separately supplied inspected
scientific-publishing package. Application test execution stays with its caller.
"""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from datetime import datetime, timezone

MODES = ("documentation-only", "evidence-review", "executable-verification")
STATUSES = ("not-evaluated", "supported-by-existing-evidence", "verified-by-executed-test",
            "failed", "blocked", "requires-researcher-review")
EVIDENCE_KINDS = ("source-inspection", "existing-test-log", "recorded-evidence-summary", "execution-receipt", "researcher-statement")
HOME = Path(__file__).resolve().parent.parent
RECIPE = "studio-session-org"
MAX_INPUT = 16 * 1024 * 1024


class DocumentationError(ValueError):
    """Carry a portable failure code and a reader-facing message from the selected stage."""
    def __init__(self, code, message):
        """Initialize the diagnostic code and ordinary ValueError message."""
        self.code = code
        super().__init__(message)


def digest(value):
    """Hash UTF-8 text or raw bytes to a lowercase SHA-256 string."""
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def canonical(value):
    """Serialize finite JSON without whitespace in stable key order for comparable identities."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def utc():
    """Return a timezone-qualified UTC timestamp for report records."""
    return datetime.now(timezone.utc).isoformat()


def safe_path(path):
    """Reject lexical exclusions before probing any member, then symlinks."""
    path = Path(path).expanduser()
    if "external_references" in path.parts:
        raise DocumentationError("excluded-path", "Excluded roots cannot be documentation inputs.")
    path = Path(os.path.abspath(path))
    for part in [*reversed(path.parents), path]:
        try:
            if stat.S_ISLNK(part.lstat().st_mode):
                raise DocumentationError("symlink-path", "Symlink routes are not accepted.")
        except FileNotFoundError:
            continue
    return path


def read_bytes(path):
    """Read bounded regular bytes through the safe path and refuse links and non-files."""
    path = safe_path(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError as exc:
        raise DocumentationError("missing-input", "A selected input is missing: " + path.name) from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_INPUT:
            raise DocumentationError("invalid-input", "Inputs must be bounded regular files.")
        raw = stream.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        raise DocumentationError("invalid-input", "Input exceeds the selected size bound.")
    return raw


def read_json(path):
    """Accept an object-shaped UTF-8 JSON record from a validated path."""
    try:
        value = json.loads(read_bytes(path))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DocumentationError("invalid-json", "Expected a UTF-8 JSON record.") from exc
    if not isinstance(value, dict):
        raise DocumentationError("invalid-json", "A record must be an object.")
    return value


def save_json(path, value):
    """Serialize a stage record with finite JSON values to the explicit output path."""
    path = safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def member_path(root, member, exclusions=()):
    """Join a lexical relative input under its selected root after exclusions."""
    if not isinstance(member, str) or not member or "\x00" in member:
        raise DocumentationError("invalid-path", "Input members must be nonempty relative paths.")
    relative = Path(member)
    if relative.is_absolute() or ".." in relative.parts or "external_references" in relative.parts:
        raise DocumentationError("scope-escape", "Input members cannot escape the selected root.")
    path = root / relative
    for excluded in exclusions:
        blocked = root / excluded
        if path == blocked or path.is_relative_to(blocked):
            raise DocumentationError("excluded-path", "A selected input is excluded.")
    return safe_path(path)


def _text(value, name, maximum=2000):
    """Validate bounded nonempty content without rewriting its spelling or whitespace."""
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\x00" in value:
        raise DocumentationError("invalid-field", name + " must be bounded nonempty text.")
    return value


def _sha(value):
    """Validate the lowercase 64-hex format of a declared content fingerprint."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise DocumentationError("invalid-sha256", "A SHA256 must contain64 lowercase hexadecimal digits.")
    return value


def discover():
    """Read the versioned catalog that describes template entry points."""
    return read_json(HOME / "catalog.json")


def engine_identity():
    """Pin the engine files and catalog in a portable versioned record."""
    from . import __version__
    return {"version": __version__, "source_pins": [{"path": "wb_documentation/" + name,
             "sha256": digest(read_bytes(HOME / "wb_documentation" / name))}
             for name in ("__init__.py", "engine.py", "__main__.py")],
            "catalog_sha256": digest(read_bytes(HOME / "catalog.json"))}


def _static_source(raw, suffix):
    """A conservative intake before Pandoc. Content never supplies tool options."""
    if suffix not in (".md", ".markdown", ".org", ".qmd"):
        raise DocumentationError("unsupported-source", "Use Markdown, Org or inert QMD documents.")
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise DocumentationError("invalid-source", "Document sources must be UTF-8.") from exc
    forbidden = [r"(?mi)^\s*(filters?|includes?|include-in-header|include-before-body|include-after-body|pre-render|post-render|resources|engine|execute|jupyter|knitr)\s*:",
                 r"(?mi)^\s*#\+(include|call|bind|macro|setupfile|babel|header):",
                 r"(?mi)^\s*(```+|~~~+)\s*\{", r"\{\{[<%]", r"(?mi)^\s*#\+begin_export\b",
                 r"(?i)<\s*(script|iframe|object|embed|form|link|style)\b", r"(?i)\bon\w+\s*=", r"(?mi)^\s*#\+begin_src\b[^\n]*:(?:eval|tangle|results)\b"]
    if any(re.search(pattern, text) for pattern in forbidden):
        raise DocumentationError("active-source", "Executable directives, raw effects and source tool configuration are rejected.")
    # A safe metadata allowlist is deliberately smaller than Quarto's schema.
    if text.startswith("---\n") or text.startswith("---\r\n"):
        pieces = re.split(r"(?m)^---\s*$", text, maxsplit=2)
        if len(pieces) < 3:
            raise DocumentationError("invalid-frontmatter", "Frontmatter must be closed.")
        front = pieces[1].strip()
        if front.startswith("{"):
            try:
                metadata = json.loads(front)
            except json.JSONDecodeError as exc:
                raise DocumentationError("invalid-frontmatter", "JSON frontmatter must be a valid descriptive object.") from exc
            if not isinstance(metadata, dict):
                raise DocumentationError("invalid-frontmatter", "Frontmatter must be a descriptive object.")
            keys = list(metadata)
        else:
            keys = re.findall(r"(?m)^[\"']?([A-Za-z][\w-]*)[\"']?\s*:", pieces[1])
        for key in keys:
            if key not in ("title", "subtitle", "author", "lang", "date", "description", "version"):
                raise DocumentationError("source-configuration", "Source frontmatter is descriptive metadata only: " + key)
    return text


def load_task(path):
    """Validate task structure, explicit source/evidence scope and requested output types, then pin inputs."""
    path = safe_path(path)
    task = read_json(path)
    if task.get("schema") != "wb.documentation.task.v1":
        raise DocumentationError("invalid-schema", "Expected wb.documentation.task.v1.")
    allowed = {"schema", "id", "title", "template", "template_version", "document_version", "language", "mode",
               "source_root", "entry", "sources", "assets", "evidence", "claims", "exclusions", "publication",
               "verification", "description", "requirements", "review"}
    if set(task) - allowed:
        raise DocumentationError("unknown-field", "Unknown task fields cannot supply execution instructions.")
    for name in ("id", "title", "template", "template_version", "document_version"):
        _text(task.get(name), name)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", task["id"]):
        raise DocumentationError("invalid-id", "Use a portable task identifier.")
    templates = {item["id"]: item for item in discover()["templates"]}
    if task["template"] not in templates or task["template_version"] != templates[task["template"]]["version"]:
        raise DocumentationError("template-version", "Select an existing versioned template.")
    task.setdefault("mode", MODES[0])
    if task["mode"] not in MODES:
        raise DocumentationError("invalid-mode", "Select documentation-only, evidence-review or executable-verification.")
    relative_root = task.get("source_root", ".")
    root = member_path(path.parent, relative_root)
    exclusions = task.setdefault("exclusions", [])
    if not isinstance(exclusions, list):
        raise DocumentationError("invalid-exclusions", "Exclusions must be explicit relative paths.")
    for item in exclusions:
        # Validate lexical shape without probing the excluded member.
        if not isinstance(item, str) or Path(item).is_absolute() or ".." in Path(item).parts:
            raise DocumentationError("invalid-exclusions", "Exclusions must remain inside source_root.")
    for field in ("sources", "assets", "evidence", "claims"):
        task.setdefault(field, [])
        if not isinstance(task[field], list):
            raise DocumentationError("invalid-field", field + " must be an array.")
    if not task["sources"] or task.get("entry") not in task["sources"] or len(set(task["sources"])) != len(task["sources"]):
        raise DocumentationError("invalid-sources", "Explicit unique sources must include entry.")
    pins = []
    for source in task["sources"]:
        selected = member_path(root, source, exclusions)
        raw = read_bytes(selected)
        _static_source(raw, selected.suffix.lower())
        pins.append({"path": source, "sha256": digest(raw), "role": "source"})
    for field in ("assets", "evidence"):
        identifiers = set()
        for item in task[field]:
            if not isinstance(item, dict) or not item.get("id") or item["id"] in identifiers:
                raise DocumentationError("invalid-registry", "Registry entries need unique IDs.")
            identifiers.add(item["id"])
            raw = read_bytes(member_path(root, item.get("path"), exclusions))
            actual = digest(raw)
            if item.get("sha256") and _sha(item["sha256"]) != actual:
                raise DocumentationError("source-pin-mismatch", "A registry input changed; prior evidence is invalid.")
            if field == "evidence":
                if item.get("kind") not in EVIDENCE_KINDS or not item.get("sha256"):
                    raise DocumentationError("invalid-evidence", "Evidence needs an explicit type and immutable receipt hash.")
                for pin in item.get("source_pins", []):
                    _sha(pin.get("sha256"))
                    if "path" in pin:
                        if digest(read_bytes(member_path(root, pin["path"], exclusions))) != pin["sha256"]:
                            raise DocumentationError("source-pin-mismatch", "An evidence source version changed.")
                    elif not pin.get("locator") or pin.get("checked") is not False:
                        raise DocumentationError("invalid-source-pin", "Unresolved locators must explicitly state checked:false.")
            pins.append({"path": item["path"], "sha256": actual, "role": field[:-1] if field == "assets" else "evidence"})
    evidence_ids = {item["id"] for item in task["evidence"]}
    claim_ids = set()
    for claim in task["claims"]:
        if not isinstance(claim, dict) or not claim.get("id") or claim["id"] in claim_ids:
            raise DocumentationError("invalid-claim", "Claims need unique IDs.")
        claim_ids.add(claim["id"])
        _text(claim.get("text"), "claim.text", 10000)
        if claim.get("status", "not-evaluated") not in STATUSES or not isinstance(claim.get("evidence", []), list):
            raise DocumentationError("invalid-status", "Claims must use the documented evidence statuses.")
        if set(claim.get("evidence", [])) - evidence_ids:
            raise DocumentationError("unknown-evidence", "A claim cites unregistered evidence.")
    publication = task.setdefault("publication", {})
    if not isinstance(publication, dict) or set(publication) - {"outputs", "navigation", "audience", "footer_text", "footer_url", "footer_link_text", "provenance_display"}:
        raise DocumentationError("invalid-publication", "Publication options are fixed descriptive fields.")
    default_outputs = ["revealjs", "pptx"] if task["template"] in ("revealjs", "pptx") else ["html"]
    outputs = publication.setdefault("outputs", default_outputs)
    if not outputs or len(set(outputs)) != len(outputs) or set(outputs) - {"html", "revealjs", "pptx"}:
        raise DocumentationError("invalid-outputs", "Outputs are html, revealjs and pptx.")
    if "html" in outputs and len(outputs) != 1:
        raise DocumentationError("mixed-publication", "Build a website and a paired slide deck as separate tasks.")
    for group in publication.get("navigation", []):
        if not isinstance(group, dict) or set(group) != {"title", "sources"} or set(group["sources"]) - set(task["sources"]):
            raise DocumentationError("invalid-navigation", "Navigation groups name only explicit sources.")
    return task, root, pins


def plan(path):
    """Describe the selected template, stage permissions and pinned sources without rendering."""
    task, _, pins = load_task(path)
    template = read_json(HOME / "templates" / task["template"] / "template.json")
    return {"schema": "wb.documentation.plan.v1", "task_id": task["id"], "title": task["title"],
            "mode": task["mode"], "template": {"id": task["template"], "version": task["template_version"]},
            "engine": engine_identity(),
            "document_version": task["document_version"], "source_pins": pins,
            "structure": template["sections"], "stages": ["discover", "plan", "author-inputs", "build", "publication-qa", "review", "report", "register"],
            "permissions": {"document_rendering": "separate explicit build", "application_execution": False,
                            "mode_grants_authority": False, "network": False, "publication": False},
            "required_inputs": {"missing_claim_versions": [c["id"] for c in task["claims"] if not c.get("source_version")],
                                "verification": "explicit caller gate and source-pinned application receipt" if task["mode"] == MODES[2] else "no application execution"},
            "limitations": ["Static plan does not invoke Pandoc, Quarto or application tests.", "Source bytes are data; descriptive tasks never authorize execution."]}


def _publisher(path):
    """Load the explicit inspected companion and verify the imported package origin."""
    path = safe_path(path)
    package = path / "wb_scientific_publishing"
    for member in ("__init__.py", "pipeline.py", "policy.py", "pandoc.py", "org.py"):
        read_bytes(package / member)
    sys.path.insert(0, str(path))
    module = importlib.import_module("wb_scientific_publishing.pipeline")
    policy = importlib.import_module("wb_scientific_publishing.policy")
    if safe_path(module.__file__).parent != package:
        raise DocumentationError("publisher-conflict", "The imported publisher differs from the selected package.")
    return module, policy


def _repin_project(package, policy):
    """Record the updated bytes of the generated project in its publication manifest."""
    manifest = read_json(package / "publication-manifest.json")
    project = package / "project"
    manifest["generated_inputs"] = {p.relative_to(project).as_posix(): digest(read_bytes(p))
                                    for p in sorted(project.rglob("*")) if p.is_file()}
    save_json(package / "publication-manifest.json", manifest)


def _website_adapter(package, publication_plan, task, policy):
    """Compose publisher-generated QMD fragments; no source grammar/render engine."""
    project = package / "project"
    grouped = []
    for source in task["sources"]:
        identifier = "root0/" + source
        sections = [s for s in publication_plan["sections"] if s["source"] == identifier]
        if sections:
            grouped.append((source, sections))
    destinations = {}
    for index, (_, sections) in enumerate(grouped):
        name = "index.qmd" if index == 0 else "page-" + digest(sections[0]["source"])[:12] + ".qmd"
        for section in sections:
            destinations[section["id"]] = name
    linked_pages = {}
    for linked in publication_plan["sources"]:
        if not linked.get("anchor"):
            continue
        matches = [s for s in publication_plan["sections"] if s["source"] == linked["id"]]
        fragment = linked.get("original_fragment", "")
        target = next((s for s in matches if not fragment or s.get("custom_id") == fragment), None)
        if target and target["id"] in destinations:
            linked_pages[linked["anchor"]] = destinations[target["id"]].replace(".qmd", ".html") + ("#" + target["id"] if fragment else "")
    pages, old_files = {}, set()
    for index, (source, sections) in enumerate(grouped):
        body_parts, metadata = [], None
        base_level = min(s["level"] for s in sections)
        for section in sections:
            old_name = "index.qmd" if section is publication_plan["sections"][0] else section["id"] + ".qmd"
            old = project / old_name
            old_files.add(old)
            text = old.read_text(encoding="utf-8")
            _, front, body = text.split("---", 2)
            if metadata is None:
                metadata = json.loads(front)
            level = min(6, max(1, section["level"] - base_level + 1))
            body = re.sub(r"(?m)^# ", "#" * level + " ", body, count=1)
            for section_id, destination in destinations.items():
                html = Path(destination).with_suffix(".html").name
                body = body.replace(section_id + ".html#" + section_id, html + "#" + section_id)
                if destination != "index.qmd":
                    body = body.replace("index.html#" + section_id, html + "#" + section_id)
            for anchor, href in linked_pages.items():
                body = body.replace("source-map.html#" + anchor, href)
            body_parts.append(body.strip())
        metadata["description"] = task["title"] + " · " + task["document_version"]
        metadata["toc"] = True
        metadata["toc-location"] = "right"
        metadata["toc-title"] = "On this page"
        pages[source] = {"filename": destinations[sections[0]["id"]], "title": sections[0]["title"],
                         "text": "---\n" + json.dumps(metadata, ensure_ascii=False, indent=2) + "\n---\n\n" + "\n\n".join(body_parts) + "\n"}
    for old in old_files:
        old.unlink()
    for page in pages.values():
        (project / page["filename"]).write_text(page["text"], encoding="utf-8")
    # A separately served static documentation origin needs same-origin search
    # JSON. This adapter changes only its generated include, never publisher or
    # application security policy. The server must expose no privileged APIs.
    (project / "publication-csp.html").write_text(
        '<meta http-equiv="Content-Security-Policy" content="frame-src \'self\' data: blob:; '
        'connect-src \'self\'; object-src \'none\'; base-uri \'self\'">', encoding="utf-8")
    def item(source):
        """Create one navigation entry from its generated page and source title."""
        return {"href": pages[source]["filename"], "text": pages[source]["title"]}
    navigation, used = [], set()
    for group in task["publication"].get("navigation", []):
        members = [s for s in group["sources"] if s in pages]
        if members:
            navigation.append({"section": group["title"], "contents": [item(s) for s in members]})
            used.update(members)
    navigation.extend(item(s) for s in task["sources"] if s in pages and s not in used)
    config = read_json(project / "_quarto.yml")
    config["website"]["navbar"] = {"title": task["title"], "left": [{"href": "index.qmd", "text": "Home"}]}
    config["website"]["sidebar"] = {"style": "docked", "search": True, "collapse-level": 2, "contents": navigation}
    config["website"]["search"] = {"location": "sidebar", "type": "textbox"}
    config["website"]["page-footer"] = {"left": "Version " + task["document_version"], "right": "Built from registered Markdown/Org sources"}
    config["format"]["html"].update({"toc": True, "toc-location": "right", "toc-title": "On this page", "code-copy": True})
    save_json(project / "_quarto.yml", config)
    save_json(package / "documentation-pages.json", {"schema": "wb.documentation.pages.v1", "pages": [{"source": s, "href": p["filename"].replace(".qmd", ".html"), "title": p["title"]} for s, p in pages.items()]})
    _repin_project(package, policy)


def build(task_path, output, publisher_root, quarto):
    """Prepare selected documents with the declared publisher and render a controlled local package."""
    task, root, pins = load_task(task_path)
    documentation_plan = plan(task_path)
    output = safe_path(output)
    if output == root or output.is_relative_to(root) or root.is_relative_to(output):
        raise DocumentationError("output-overlap", "Build products need a separate root from maintained inputs.")
    if output.exists() and any(output.iterdir()):
        raise DocumentationError("output-exists", "Use a new output directory; prior builds are preserved.")
    pipeline, policy = _publisher(publisher_root)
    scope = policy.Scope([root], [root / e for e in task["exclusions"]])
    outputs = task["publication"]["outputs"]
    override = {"application": "research-website" if outputs == ["html"] else "research-presentation",
                "outputs": outputs, "title": task["title"], "sources": [s for s in task["sources"] if s != task["entry"]],
                "execution": "disabled", "deployment": "none"}
    # The publisher resolves declared extra sources relative to the entry parent.
    parent = Path(task["entry"]).parent
    override["sources"] = [os.path.relpath(s, parent) for s in task["sources"] if s != task["entry"]]
    for public, native in (("audience", "audience"), ("footer_text", "footer-text"), ("footer_url", "footer-url"),
                           ("footer_link_text", "footer-link-text"), ("provenance_display", "provenance-display")):
        if public in task["publication"]:
            override[native] = task["publication"][public]
    publication_plan = pipeline.create_plan(root / task["entry"], scope, quarto, override=override)
    pipeline.generate(publication_plan, scope, quarto, output)
    if outputs == ["html"]:
        _website_adapter(output, publication_plan, task, policy)
    attempts = []
    record = {"schema": "wb.documentation.build.v1", "task_id": task["id"], "mode": task["mode"], "source_pins": pins,
              "engine": engine_identity(),
              "document_version": task["document_version"], "application_tests_executed": False,
              "requested_outputs": outputs, "attempts": attempts, "status": "not-evaluated", "started_utc": utc()}
    save_json(output / "documentation-build.json", record)
    rendered = []
    for target in outputs:
        try:
            result = pipeline.render(output, quarto, [target])
            manifest = read_json(output / "publication-manifest.json")
            rendered.extend(manifest.get("rendered", []))
            # validation for a single format can flag other requested formats;
            # final combined validation below is the publication QA decision.
            log = read_bytes(output / "render-log.json").decode("utf-8") if (output / "render-log.json").is_file() else None
            attempts.append({"format": target, "status": "rendered", "validation": result,
                             "render_log": json.loads(log) if log else []})
        except Exception as exc:
            observed = {"html": "_site/index.html", "revealjs": "slides.html", "pptx": "publication.pptx"}[target]
            attempts.append({"format": target, "status": "failed", "code": getattr(exc, "code", "render-error"),
                             "message": str(exc), "output_observed": (output / "project" / observed).is_file()})
        record["attempts"] = attempts
        save_json(output / "documentation-build.json", record)
    manifest = read_json(output / "publication-manifest.json")
    manifest["rendered"] = list(dict.fromkeys(rendered))
    save_json(output / "publication-manifest.json", manifest)
    qa = pipeline.validate(output)
    for attempt in attempts:
        if attempt["status"] == "failed":
            qa["findings"].append({"code": "requested_output_failed", "format": attempt["format"]})
    _, _, latest_pins = load_task(task_path)
    if latest_pins != pins:
        qa["findings"].append({"code": "source_changed_during_build"})
    if qa["findings"]:
        qa["status"] = "FAIL"
    save_json(output / "publication-qa.json", qa)
    record.update(status="failed" if any(a["status"] == "failed" for a in attempts) or qa["status"] != "PASS" else "built",
                  completed_utc=utc(), rendered=manifest["rendered"], publication_qa=qa["status"])
    save_json(output / "documentation-build.json", record)
    save_json(output / "documentation-plan.json", documentation_plan)
    return record


def publication_qa(task_path, package, publisher_root):
    """Verify a generated package against its declared source task and selected publisher."""
    task, _, pins = load_task(task_path)
    package = safe_path(package)
    built = read_json(package / "documentation-build.json")
    if built["task_id"] != task["id"] or built["source_pins"] != pins:
        raise DocumentationError("source-pin-mismatch", "Build belongs to a different task/source version.")
    pipeline, _ = _publisher(publisher_root)
    result = pipeline.validate(package)
    for attempt in built.get("attempts", []):
        if attempt["status"] == "failed":
            result["findings"].append({"code": "requested_output_failed", "format": attempt["format"]})
    if result["findings"]:
        result["status"] = "FAIL"
    save_json(package / "publication-qa.json", result)
    return result


def verification_gate(task_path, authorization_path=None, recipe=RECIPE, request=None):
    """Return a decision before the caller starts its independently owned runner.

    This function never starts a process, imports the runner, or grants privileges.
    Authorization files are explicit caller records, not a cryptographic trust root.
    """
    task, root, pins = load_task(task_path)
    result = {"schema": "wb.documentation.gate.v1", "task_id": task["id"], "mode": task["mode"],
              "recipe_id": recipe, "status": "blocked", "allowed": False, "source_pins": pins,
              "application_tests_executed": False}
    def blocked(reason):
        """Return a reason and identity for the refused recipe without executing it."""
        result["reason"] = reason
        result["gate_sha256"] = digest(canonical(result))
        return result
    if task["mode"] != MODES[2]:
        return blocked("The selected mode forbids new application behavior evaluation.")
    if recipe != RECIPE:
        return blocked("The recipe is not an explicitly supported verification recipe.")
    if authorization_path is None:
        return blocked("An explicit scoped authorization record is required.")
    auth = read_json(authorization_path)
    if (auth.get("schema") != "wb.documentation.authorization.v1" or auth.get("task_id") != task["id"]
            or auth.get("mode") != MODES[2] or auth.get("recipe_id") != recipe or auth.get("authorized") is not True):
        return blocked("Authorization does not match this task, mode and recipe.")
    runner = auth.get("runner", {})
    if not runner.get("path") or not runner.get("sha256"):
        return blocked("Authorization must pin the caller-owned runner.")
    try:
        runner_path = safe_path(Path(authorization_path).parent / runner["path"])
        if digest(read_bytes(runner_path)) != _sha(runner["sha256"]):
            return blocked("The authorized runner source pin changed.")
    except DocumentationError as exc:
        return blocked(str(exc))
    if auth.get("source_pins") != pins:
        return blocked("Authorization source pins differ from the current task.")
    request = request or task.get("verification", {})
    required = request.get("required_privileges", [])
    granted = auth.get("privileges", {})
    if not isinstance(required, list) or any(not isinstance(p, str) or granted.get(p) is not True for p in required):
        return blocked("A required privilege is unavailable; the caller must not launch this scenario.")
    result.update(status="authorized-for-caller", allowed=True, runner={"path": str(runner_path), "sha256": runner["sha256"]},
                  reason="The source-pinned caller may run only the authorized recipe within its existing authority.")
    result["gate_sha256"] = digest(canonical(result))
    return result


def review(task_path, receipt_path=None, package=None):
    """Evaluate declared evidence and optional execution receipts without running an application."""
    task, root, pins = load_task(task_path)
    evidence = {e["id"]: e for e in task["evidence"]}
    result = {"schema": "wb.documentation.report.v1", "task_id": task["id"], "mode": task["mode"], "source_pins": pins,
              "claims": [], "publication_qa": {"status": "not-evaluated"},
              "execution": {"status": "not-evaluated", "limitations": ["The engine does not execute application tests."]},
              "limitations": ["Report statuses are bounded evidence assessments, not scientific or release approval."]}
    receipt = None
    receipt_sha256 = None
    receipt_version = None
    if receipt_path:
        if task["mode"] != MODES[2]:
            raise DocumentationError("mode-forbids-execution-evidence", "A/B do not import new execution receipts; use existing evidence review in B.")
        receipt = read_json(receipt_path)
        if (receipt.get("schema") != "wb.documentation.execution.v1" or receipt.get("task_id") != task["id"]
                or receipt.get("recipe_id") != RECIPE or receipt.get("source_pins") != pins):
            raise DocumentationError("source-pin-mismatch", "Execution receipt does not match the current task/source version.")
        if receipt.get("application_tests_executed") is not True:
            raise DocumentationError("invalid-receipt", "Execution-derived claim status requires an explicit actual-test attestation.")
        _text(receipt.get("executed_at"), "execution timestamp")
        if not isinstance(receipt.get("limitations", []), list) or any(not isinstance(s, str) for s in receipt.get("limitations", [])):
            raise DocumentationError("invalid-receipt", "Retain the caller's bounded execution limitations.")
        for field in ("gate_sha256",):
            _sha(receipt.get(field))
        runner = receipt.get("runner", {})
        if digest(read_bytes(safe_path(Path(receipt_path).parent / runner.get("path", "")))) != _sha(runner.get("sha256")):
            raise DocumentationError("source-pin-mismatch", "Execution runner identity changed.")
        scenarios = receipt.get("scenarios", [])
        if not isinstance(scenarios, list) or any(not isinstance(s, dict) or s.get("status") not in STATUSES
                or not (s.get("claim_id") or s.get("id")) for s in scenarios):
            raise DocumentationError("invalid-receipt", "Execution scenarios must have explicit supported statuses.")
        implementation_pins = receipt.get("implementation_pins", {})
        if not isinstance(implementation_pins, dict):
            raise DocumentationError("invalid-receipt", "Implementation version context must be a locator-to-SHA256 map.")
        for locator, sha256 in implementation_pins.items():
            _text(locator, "implementation locator")
            _sha(sha256)
        implementation_version = digest(canonical(implementation_pins)) if implementation_pins else None
        receipt_version = receipt.get("source_version") or implementation_version
        receipt_sha256 = digest(read_bytes(receipt_path))
        result["execution"] = {"status": "receipt-imported", "receipt_sha256": receipt_sha256,
                               "application_tests_executed": True, "scenarios": scenarios,
                               "executed_at": receipt["executed_at"],
                               "implementation_pins": implementation_pins,
                               "implementation_version_sha256": implementation_version,
                               "source_version": receipt_version,
                               "limitations": ["Source-pinned caller attestation; receipt import does not independently prove execution.",
                                               "Implementation pins are retained version context; the report importer does not re-execute or independently inspect that implementation."] + receipt.get("limitations", [])}
    for claim in task["claims"]:
        status, reason = "not-evaluated", "Documentation-only mode performs no behavior evaluation."
        refs = claim.get("evidence", [])
        if task["mode"] != MODES[0]:
            status = claim.get("status", "not-evaluated")
            matching = [s for s in (receipt or {}).get("scenarios", [])
                        if (s.get("claim_id") or s.get("id")) == claim["id"]]
            if task["mode"] == MODES[2] and matching:
                if not claim.get("source_version"):
                    status, reason = "blocked", "Executed claim assessment requires an explicit claim source version."
                elif receipt_version and claim["source_version"] != receipt_version:
                    status, reason = "blocked", "Claim and execution receipt implementation versions differ."
                else:
                    observed = {s["status"] for s in matching}
                    status = next(s for s in ("failed", "blocked", "requires-researcher-review", "not-evaluated",
                                             "supported-by-existing-evidence", "verified-by-executed-test") if s in observed)
                    reason = "Matching source-pinned scenario attestation; its observed status is retained without independent execution or scientific certification."
            elif status in (STATUSES[1], STATUSES[2]):
                if not claim.get("source_version") or not refs:
                    status, reason = "blocked", "Supported claims require a source version and registered evidence."
                elif any(not evidence[r].get("source_version") or evidence[r]["source_version"] != claim["source_version"] for r in refs):
                    status, reason = "blocked", "Claim and evidence source versions must match."
                elif any(claim["id"] not in evidence[r].get("supports", []) for r in refs):
                    status, reason = "blocked", "Registered evidence must explicitly support this claim ID."
                elif status == STATUSES[2]:
                    status, reason = "blocked", "Executed verification requires a matching current C-mode scenario receipt."
                else:
                    reason = "Existing versioned evidence reviewed; no new application test was run."
            else:
                reason = claim.get("reason", "No new behavior verification is implied by this status.")
        assessment = {"id": claim["id"], "status": status, "evidence": refs, "reason": reason,
                      "source_version": claim.get("source_version")}
        if task["mode"] == MODES[2] and receipt is not None and matching:
            assessment["execution_receipt_sha256"] = receipt_sha256
            assessment["scenario_ids"] = [s.get("id") or s.get("claim_id") for s in matching]
        result["claims"].append(assessment)
    if package:
        package = safe_path(package)
        built = read_json(package / "documentation-build.json")
        if built.get("source_pins") != pins or built.get("task_id") != task["id"]:
            raise DocumentationError("source-pin-mismatch", "Publication QA belongs to changed inputs.")
        qa = read_json(package / "publication-qa.json")
        result["publication_qa"] = {"status": qa.get("status", "not-evaluated"), "report": "publication-qa.json"}
    return result


def register(task_path, package=None):
    """Return local registration metadata describing the requested document edition."""
    task, _, pins = load_task(task_path)
    return {"schema": "wb.documentation.registration.v1", "id": task["id"], "title": task["title"],
            "version": task["document_version"], "template": task["template"], "template_version": task["template_version"],
            "mode": task["mode"], "source_pins": pins, "publication": "prepared-local" if package else "not-built",
            "external_registration_performed": False, "package": str(safe_path(package)) if package else None}


def impact(task_path, baseline_path):
    """Finite maintenance comparison; no source crawl or automatic execution."""
    task, _, pins = load_task(task_path)
    baseline = read_json(baseline_path)
    if baseline.get("task_id") != task["id"] or not isinstance(baseline.get("source_pins"), list):
        raise DocumentationError("invalid-baseline", "Choose this task's previous plan or build record.")
    previous = {(p["path"], p.get("role", "source")): p["sha256"] for p in baseline["source_pins"]}
    current = {(p["path"], p.get("role", "source")): p["sha256"] for p in pins}
    changed = [key for key in current if key in previous and current[key] != previous[key]]
    added = [key for key in current if key not in previous]
    removed = [key for key in previous if key not in current]
    changed_paths = {p for p, _ in changed + added + removed}
    affected_evidence = {e["id"] for e in task["evidence"] if e["path"] in changed_paths or any(
        p.get("path") in changed_paths for p in e.get("source_pins", []))}
    source_change = any(role == "source" for _, role in changed + added + removed)
    registry_change = any(a["path"] in changed_paths and a.get("role") in ("source-registry", "evidence-registry") for a in task["assets"])
    affected_claims = [c["id"] for c in task["claims"] if source_change or registry_change or affected_evidence.intersection(c.get("evidence", []))]
    def members(values):
        """Convert stable path/role identifiers into record objects for the impact output."""
        return [{"path": p, "role": role} for p, role in values]
    return {"schema": "wb.documentation.impact.v1", "task_id": task["id"], "mode": task["mode"],
            "changed": members(changed), "added": members(added), "removed": members(removed),
            "affected_claims": affected_claims, "rebuild_required": bool(changed or added or removed),
            "new_verification_authorized": False,
            "limitations": ["Explicit local registry comparison only; unresolved external locators are not accessed.",
                            "Source or source-registry changes conservatively require claim review; no automatic test launch."]}
