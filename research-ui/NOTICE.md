# Attribution and scope

Gunwoo Park directed the independent React/TypeScript integration, parser,
source-selection helpers, SVG allowlist, synthetic fixtures and documentation.
The new generic material uses the MIT grant in LICENSE.

Paper & Ink adopts seven explicitly requested color values from the researcher's
own stylesheet (first 60 lines inspected). No site text, layout,
imagery, font or runtime was copied. No external UI/mockup implementation was used.

MathJax **3.2.2** is an independently obtained, unmodified runtime library under
Apache-2.0. Its exact supplied license is retained at
`third_party/MathJax-3.2.2/LICENSE`. Upstream package: `mathjax-full` 3.2.2,
<https://github.com/mathjax/MathJax-src/>. Only local MathJax APIs/configuration
modules are imported here; integration is not an upstream source modification.
Consumers bundling/distributing MathJax must preserve its applicable license and
notices, source attribution, patent/trademark conditions and any other dependency
obligations. This template's MIT does not replace those terms or grant trademark use.

MathJax's declared npm dependency closure includes esm, mhchemparser,
mj-context-menu and speech-rule-engine. They keep their own versions/terms; the
declared closure and actually bundled modules are different inventories. This
component does not enable menu, speech, remote maps, HTML/URL packages, autoload,
CDN or remote graphics. The consuming application's exact lockfile/build graph
and bundled third-party notices own its shipped edition.

The optional Org workspace adapts the project's MIT-licensed Jupyter Org
reader and dialog code. Gunwoo Park directed the extraction. Its standalone
calibration example uses invented readings. No Jupyter or Studio service,
private note, file or research data is included.

React and React DOM are MIT-licensed peer libraries. The offline example
build includes their runtime and scheduler. Its builder retains their
licenses alongside the MathJax license in NOTICES.txt. Keep that file
with any copy of the example. Validation and build tools retain their terms.
Local preparation does not authorize public release, scientific-data disclosure
or certify security. Source math/code/links stay inert; source versions and backend
permissions remain consumer-owned.
