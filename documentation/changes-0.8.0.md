# What can I do with a saved question?

[Collection](../README.md) · [Copying](../PACKAGING.org) · [Project direction and editorial assistance](../README.md#ai-assistance)

This local 0.8.0 candidate is compared with the [11 December public tree](changes-0.6.1.md) (`5f42918`). The 0.6.1 and 0.7.0 notes describe intervening local selections.

Imagine a graph that looks steeper when you move the fitting window. Start with the saved observations. A short calculation in the browser can show the difference without starting a Notebook server or running the original cells.

## Try a reading with adjustable limits

Use Python 3.11 or later and Quarto 1.8.26 on a POSIX system. Start at the collection root. The output goes to a new temporary directory. This example uses synthetic data and needs no account.

```sh
Q="$(command -v quarto)"
D="$(mktemp -d)"
cd scientific-publishing
X="$PWD/examples/notebook"
python3 -B -m wb_scientific_publishing --quarto "$Q" notebook build \
  --root "$X" --source "$X/series.ipynb" --records "$X/events.json" \
  --plan "$X/custom.json" --view interactive --panels "$X/panel.json" \
  --output "$D/reading"
python3 -B -m wb_scientific_publishing notebook check --edition "$D/reading"
printf '%s\n' "$D/reading/note.html"
cd ..
```

Open the printed file. In **Change the interval**, move **End** to 5 s, then **Start** to 3 s. The slope changes from 2 to 3.5 m/s. **Original window** restores the starting plot. The [Notebook protocol](../scientific-publishing/docs/NOTEBOOK.org) covers static notes, query ordering, custom sections, multipage readings and optional Chromium printing. A saved widget that needs a live kernel still needs a fallback.

## Choose a second example

| Question | Start here | What to check |
|---|---|---|
| Can I return to the source behind an equation? | [Build the Org calibration desk](../research-ui/examples/org-workspace/README.md) with Node 24 and npm 11. | Follow an equation into the editor. Change the draft and refresh. Export a separate reading. The example runs locally after the build. |
| Can another cell stay usable during a calculation? | [Follow a registered local task](../agent-interface/README.md) in Python. | Keep the job ID and request the result explicitly. A job completing gives no permission to replace another cell. Applications provide their own connection and policy. |
| Which plot belongs in a saved note? | [Use the Notebook figure size and optional controls](../plot-styles/README.md#jupyter-notebook-figures-and-sliders). | Keep the conditions and a static image. Notebook sliders use `wb-plot-styles[notebook]` and an enabled widget frontend. `wb-style` remains the separate plotting edition. |
| Did the interrupted submission finish? | [Recover a reply by hand](../methods/operation-recovery/README.md), then read [the optional SDK connection](../wb-python/docs/API.org#application-link). | Look up the original action before sending anything else. A second question with identical text can be a different operation. |
| Would the map notice a missing file? | [Count the boxes independently](../methods/periodic-maintenance/README.md) or inspect [the edition behind a link](../methods/relationship-reading/README.md). | The second exercise separates a reachable path from the expected content. The guides name optional Plugin inputs. |
| Can I revisit a disagreement later? | [Preserve an objection](../methods/research-review/README.md) and [check coverage](../methods/decision-coverage/README.md). | Recover the unresolved question even if the total observation count stays the same. |

## Copy one component

Use an unmodified distribution for the manifest check. Work outside that tree.

```sh
python3 -B tools/verify_manifest.py
copies="$(mktemp -d)"
python3 -B tools/export_template.py --template research-ui --destination "$copies/research-ui"
python3 -B tools/export_template.py --template agent-interface --destination "$copies/tasks"
python3 -B tools/export_template.py --template scientific-publishing --destination "$copies/publishing"
```

The [catalog](../templates.json) identifies the packages and [the reference](collection-guide/_reference.md) lists installation requirements. The Org workspace is a source kit. Applications build it into their own interface. The Jupyter application is supplied separately and requires its own compatible Client. Ordinary SDK validation and the reading above work independently.

## Moving from the previous collection

The [0.7.0 selection](changes-0.7.0.md) introduced the ontology exercises. This edition adds selectable sources for `research-ui` 0.2.0, `agent-interface` 0.2.0 and `scientific-publishing` 0.4.0. Use `plot-styles` 0.2.1 with `wb-style` 0.2.0. Public `wb-python` 0.10.0 adds the optional ApplicationLink to 0.9.0. The base import stays independent of the Client. Keep an existing service in its own environment until its operator checks the connection and permissions. The [short methods](../methods/README.md) travel with the collection.

The solver and reference data are unchanged. Read [license scope](../LICENSE_SCOPE.md) before redistribution. The new reader and controls demonstrate presentation and recovery. Confirm any scientific interpretation against the underlying study.
