# Quarto comparison documentation template

[AI-generated text](#ai-assistance)

Use this example to publish a long, navigable HTML report from multiple
Markdown chapters and a short Reveal.js deck. Both show the same synthetic
diffusivity, viscosity and osmotic-pressure comparison, with a real source
diff and a linked CSV. Edit the report and slides in a copied folder.

## Render the example

Install Python 3.10 or later and Quarto 1.8.26 in your chosen environment and make `quarto` available on
`PATH`. From this template folder, with an existing parent for the build:

```sh
sh render.sh /tmp/comparison-example
```

Choose a fresh build path on each run. Open `site/report.html` for the
continuous document with outline and code-copy controls. Open
`site/slides.html` for the presentation. Both render from local assets.
The [local theme](reader.scss) includes News Cycle and Lato. Rendering
works offline with these files and the specified Quarto installation.
The [reader formatter](tools/reader_slides.py) removes optional speaker, menu,
search, zoom and export plugins from this build. Use the arrow keys to
navigate. A different Quarto build may need a fresh review of its assets.
To save a presentation PDF, open `site/slides.html?print-pdf` in Chromium,
print with background graphics, and turn off printer headers and footers.

Read the report's Markdown chapters directly
[guide](_guide.md), [methods](_methods.md), [results](_results.md),
[source comparison](_code.md) and [review](_review.md).
[report.qmd](report.qmd) assembles them.
[slides.qmd](slides.qmd) names stable slide IDs and the shared figure.
`_quarto.yml` selects render targets and sidecar resources. The inputs
include both PDF and PNG figures and an explicit-license scope.

## Adapt the worked example

Replace the [reference model](models/reference.py) and
[candidate model](models/candidate.py) and set the concentration grid,
quantity labels and tolerance in [tools/make_example.py](tools/make_example.py).
The generator requires Python 3.11+, Matplotlib and the Workbench
`wb_plot_styles` package from the `plot-styles` template. Select the installed
package or add that template checkout to `PYTHONPATH`. The example uses
`personal` in monochrome mode, with red reserved for the revised series.
Physical labels use Mathtext, including `$\eta/\eta_s$`. From the template folder:

```sh
python3 -B tools/make_example.py /tmp/wb-comparison-data
```

The generator stages scientific-notation CSV, data table, source diff and two
figure formats beneath the new destination. Compare them with your intended
model and copy the named outputs into your working copy before rerendering.
The bundled case uses synthetic polynomials throughout.

## Software citations and license records

Start with the [worked table](_software-notices.md) and [shared style](software-notices.css).
Keep this section at the end of each analysis. The report and slides include the same
source. For a dense report, use a short table in the deck and link each condensed
claim to the full record. Keep the last page readable when printed.

Use **Material** for the recognizable name. In **Citation or notice to retain**,
write a short explanation of who supplied which part, how the analysis used it,
which edition the reader can identify, and which attribution or notice travels
with it. Point to the actual citation file, license, notice, import record or
retained input. Distinguish the upstream snapshot from the derivative run.
Use a short identifier in the prose and put the [full file list](_digests.md)
in smaller type immediately after the notices. Begin with eight hex digits
and extend colliding prefixes until each identifies one distinct value in
the document. Repeated references share the same ID. Recheck after each
edit. Keep full, copyable values for verification, manifests and commands.
A document prefix alone cannot establish file integrity or select a unique
repository object. A digest identifies bytes and grants no permission.

The optional [table helper](tools/digest_table.py) reads a JSON object mapping
plain display names to verified lowercase SHA-256 strings on standard input.
It formats supplied values and never opens a named input file. After a model edit, recompute its hash, update `_digests.md` and change the matching short ID in `_software-notices.md`. Match the print footer in `slide-navigation.html` to the edition in `slides.qmd`. For example,
in a working copy with Python 3.11+, generate the example from the model.

```sh
python3 -c 'import hashlib,json,pathlib; p=pathlib.Path("models/candidate.py"); print(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest()}))' | python3 -B tools/digest_table.py
```

Compare the result with `_digests.md`. Update the inline IDs and appendix
together, preserving the file-to-material relationship in print. Include the
same list in separate deliverables and check readability and copy accuracy.

Check the installed editions for build tools and distinguish them from embedded
libraries, fonts and data. Replace these examples with the materials actually
used. State unknowns and separate release review. Preserve required license
texts as adjacent files. Test the order, labels, links, wrapping, alternating
row backgrounds, copied identifiers and print output. Preserve the two columns
when reusing this pattern in a notebook or a standalone analysis view.

## Edit the report or slides

Use **Edit** in either rendered view to see which files to open. In the
presentation it opens the editing instructions slide in the same deck. Edit
[slides.qmd](slides.qmd) for slide text, [report.qmd](report.qmd) for report
structure, and the named Markdown chapter for its content. Rebuild from
your edited files. In the existing User-in-Loop Review Conversation, share
the edited source or identify the source file, heading and edition.

For portable PDF links, use the optional Python 3.11+ helper with `pypdf`
available. Pass the exact local deck URL used for printing and a new output.

```sh
python3 tools/portable_pdf.py /tmp/comparison-example/site/slides.html \
  /tmp/slides.browser.pdf /tmp/slides.pdf
```

Keep the resulting PDF beside the rendered report and CSV so their relative
links resolve in PDF readers that support relative file links. See
[rendered asset notices](THIRD_PARTY_NOTICES.md) for browser library terms.

## Author and project information

**Author and Project Director:** Gunwoo Park. [License](LICENSE)

Project overview: <https://github.com/gwpark-git/agentic-workbench>  
wb-templates repository: <https://github.com/gwpark-git/wb-templates>

### AI assistance

OpenAI Codex assisted with documentation drafting and editing under Gunwoo
Park's direction. Publication uses wb-plugins Publication Support and
User-in-Loop Review.

## How can I check the report and slides together?

Copy the comparison example with its data and notices. Make a change in the copy and render to a fresh directory. Compare one value in both outputs with the supplied CSV.

<!-- wb:diagram documentation-quarto -->
```mermaid
flowchart TD
    accTitle: How can I check the report and slides together?
    n_reader["Reader comparing two formats"]
    n_pick["Copy the example and choose a new directory"]
    n_source["Local assets, CSV, Python and Quarto"]
    n_ok{"Is the renderer ready and the output new?"}
    n_no["Check prerequisites and destination"]
    n_show["Build the report and slides together"]
    n_done["Check one value against the source in both"]
    n_reader --> n_pick
    n_pick --> n_source
    n_source --> n_ok
    n_ok -->|No| n_no
    n_ok -->|Yes| n_show
    n_show --> n_done
```
<!-- /wb:diagram -->

Keep the local assets and notices together. These synthetic examples teach report preparation. A successful build alone cannot verify a scientific result.

[Mermaid source](diagrams/documentation-quarto.mmd) · [Diagram provenance](#ai-assistance)
