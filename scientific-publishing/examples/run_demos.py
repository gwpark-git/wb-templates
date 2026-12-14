#!/usr/bin/env python3
"""Explicit synthetic preparation, then nonexecuting publication of three cases."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plot-style-root", help="Optional explicitly selected read-only style checkout")
    parser.add_argument("--quarto", required=True)
    parser.add_argument("--work", required=True, help="New directory outside maintained source")
    args = parser.parse_args()
    # Resolve the owning template from the copy that contains these examples.
    source = Path(__file__).resolve().parent
    template = source.parent
    sys.path.insert(0, str(template))
    if args.plot_style_root: sys.path.insert(0, str(Path(args.plot_style_root).resolve()))
    from wb_scientific_publishing.pipeline import create_plan, generate, render
    from wb_scientific_publishing.policy import Scope, digest, save_json
    from wb_scientific_publishing.integrations import personal_colors, make_reference_pptx
    from wb_scientific_publishing.package import attach_presentation, archive_package
    work = Path(args.work).absolute()
    Scope([source, template]).output(work)
    quarto = str(Path(args.quarto).absolute())
    inputs = work / "inputs"
    # Copy only the example inputs. The runner and generated files stay separate.
    inputs.mkdir(parents=True)
    for name in ("diffusion-interactive.html", "lecture.org", "methods.md",
                 "references.json", "research.org", "website.org"):
        shutil.copy2(source / name, inputs / name)
    figures = inputs / "figures"
    figures.mkdir()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from contextlib import nullcontext
    appearance = personal_colors() if args.plot_style_root else None
    if args.plot_style_root:
        from wb_plot_styles import style_context
        context = style_context(color_mode="color")
    else:
        context = nullcontext({"source": "matplotlib-default"})
    with context as styling:
        times = np.linspace(0, 1, 101)
        fig, ax = plt.subplots()
        for diffusivity in (.2, .7):
            ax.plot(times, 2 * diffusivity * times, label=f"D = {diffusivity}")
        ax.set(xlabel="Time (dimensionless)", ylabel="Mean square displacement", xlim=(0, 1))
        ax.legend()
        fig.savefig(figures / "diffusion.png", dpi=300, bbox_inches="tight")
        plt.close(fig)
        fig, ax = plt.subplots()
        ax.plot(times, np.exp(-times), label="Exact amplitude")
        points = np.arange(11) * .1
        ax.plot(points, .9 ** np.arange(11), "o--", label="Euler, h = 0.1")
        ax.set(xlabel="Time (dimensionless)", ylabel="Mode amplitude", xlim=(0, 1))
        ax.legend()
        fig.savefig(figures / "convergence.png", dpi=300, bbox_inches="tight")
        plt.close(fig)
    steps = [.1, .05, .025]
    errors = [abs((1 - h) ** round(1 / h) - np.exp(-1)) for h in steps]
    orders = [None, *[float(np.log2(errors[i-1] / errors[i])) for i in (1, 2)]]
    if not all(.9 < order < 1.1 for order in orders[1:]):
        raise RuntimeError("Synthetic scalar verification criterion failed")
    save_json(inputs / "synthetic-verification.json", {"h": steps, "errors": errors, "orders": orders,
        "scope": "Forward Euler applied to prescribed eigenmode amplitude, not a PDE solver validation"})
    html = inputs / "diffusion-interactive.html"
    html.write_text(html.read_text().replace("WB_ACCENT", appearance["accent"] if appearance else "#20536a"))
    make_reference_pptx(inputs / "reference.pptx", appearance=appearance)
    # Saved notebook outputs are imported; its deliberately failing cell stays inert.
    import base64
    save_json(inputs / "saved.ipynb", {"nbformat": 4, "nbformat_minor": 5, "metadata": {}, "cells": [
        {"cell_type": "markdown", "id": "heading", "metadata": {}, "source": ["## Saved computational output\n", "Synthetic saved image; no cell is executed.\n"]},
        {"cell_type": "code", "id": "inert", "metadata": {}, "execution_count": 1,
         "source": ["raise RuntimeError('PUBLICATION_NOTEBOOK_MUST_NOT_EXECUTE')"], "outputs": [
             {"output_type": "display_data", "metadata": {}, "data": {"image/png": base64.b64encode((figures / "convergence.png").read_bytes()).decode()}}]}]})
    dependencies = {"appearance": appearance, "rendering": styling}
    if args.plot_style_root:
        style_root = Path(args.plot_style_root).absolute()
        dependencies["read_only_style_sources"] = {p.relative_to(style_root).as_posix(): digest(p.read_bytes())
            for p in (style_root / "wb_plot_styles/__init__.py", style_root / "wb_plot_styles/presets.json")}
    save_json(work / "dependency-provenance.json", dependencies)
    before = {p.relative_to(inputs).as_posix(): digest(p.read_bytes()) for p in inputs.rglob("*") if p.is_file()}
    scope = Scope([inputs])
    decisions = {
        "Introduce the stochastic model before its numerical discretization.": "Source-order selection puts Physical background and Overdamped dynamics before Numerical integration; no claim rewritten.",
        "Use saved figures and add conceptual questions; do not run the code example.": "Selected existing figure and Conceptual questions section; inert fenced code retained and all execution disabled."}
    results = {}
    for name, document in (("lecture", "lecture.org"), ("research", "research.org"), ("website", "website.org")):
        interactions = [{"section": "Interactive observable", "html": "diffusion-interactive.html",
                         "static": "figures/diffusion.png", "caption": "Synthetic analytical diffusion observable"}] if name == "lecture" else []
        override = {"sources": ["methods.md", "saved.ipynb"]} if name == "research" else None
        plan = create_plan(inputs / document, scope, quarto, decisions=decisions, interactions=interactions, override=override)
        plan["transformations"].append({"actor": "current Workbench agent", "operation": "source-preserving selection",
            "description": "Synthetic source authored for this demonstration. No research conclusions inferred or rewritten."})
        # The digest is calculated again by generate; the plan checksum is an audit aid.
        package = generate(plan, scope, quarto, work / name, appearance=appearance)
        if name == "website": attach_presentation(package, work / "research")
        report = render(package, quarto)
        if report["status"] != "PASS": raise RuntimeError(json.dumps(report, indent=2))
        archive_package(package, work / (name + ".zip"))
        results[name] = report
        print(f"{name}: {report['status']} ({len(report['outputs'])} outputs)", flush=True)
    # Same authoritative Org material, different selected teaching depth.
    intro = create_plan(inputs / "lecture.org", scope, quarto, decisions=decisions,
        override={"title": "Brownian dynamics: introductory overview", "audience": "Introductory students",
                  "include": ["Physical background", "Mean square displacement", "Conceptual questions"],
                  "outputs": ["revealjs"], "incremental": False, "supplementary-notes": False})
    intro_package = generate(intro, scope, quarto, work / "lecture-intro", appearance=appearance)
    results["lecture-intro"] = render(intro_package, quarto)
    after = {p.relative_to(inputs).as_posix(): digest(p.read_bytes()) for p in inputs.rglob("*") if p.is_file()}
    if before != after: raise RuntimeError("Publication modified an input")
    save_json(work / "demo-results.json", {"results": results, "source_bytes_unchanged": True,
        "synthetic_data": True, "computational_preparation": "explicit run_demos.py only",
        "publication_execution": "disabled", "deployment": "none", "dependency_provenance": dependencies})
    return 0


if __name__ == "__main__": raise SystemExit(main())
