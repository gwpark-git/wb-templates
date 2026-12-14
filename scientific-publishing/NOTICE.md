# Scope, provenance and dependencies

Gunwoo Park directed the implementation and English documentation.

The accompanying MIT license covers this child's new code and generic themes.
Input documents, notebook outputs, scientific figures and user reference PPTX
files retain their owners and terms; packaging grants no additional rights.

Quarto and its bundled Pandoc, Reveal.js and supporting libraries are external
dependencies under their upstream terms. The package does not vendor them or
claim their authorship. Optional integration imports existing wb_interactive
and plot-style APIs without copying them. The optional personal
preset is supplied separately by the plot-styles package. Its project-owned
code is available under that package's MIT grant. Keep its credits and
third-party dependency notices with any copy.

The optional reference builder uses python-pptx and its packaged default
presentation resource. Preserve the applicable upstream terms. Browser checks
use separately obtained Playwright/Chromium. Scientific and visual validation
claims are limited to the explicitly exercised cases.

The Notebook reader embeds the MIT notice for the template's generic
styles and script. Keep the notice in any substantial copy. Its example
inputs are synthetic. Saved materials, editorial contributions and panel
data retain their own attribution and terms. For the assisted Notebook
edition see the [generation details](docs/NOTEBOOK.org#generation).
