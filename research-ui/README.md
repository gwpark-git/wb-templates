# wb research UI · 0.2.0

[AI-generated text](provenance.json) · Project direction by **Gunwoo Park**

Reusable **Paper & Ink** colors, an inert Org source/reading view with authorized editing callbacks, source-bound
context-selection helpers and a locally bundled MathJax scientific-math view.
Application state, API permissions, comments, agent queues and execution belong
to the consuming application. This package makes no direct API request and runs no
Org/Babel, shell, generated script, raw HTML or remote embed. Workspace image URLs
come only from an injected resolver and are restricted to the consuming origin.

[Contract and security boundaries](docs/CONTRACT.org) / [Math configuration](math-config.json) /
[Color tokens](paper-and-ink.tokens.json) / [Attribution and dependency scope](NOTICE.md)

## Try the Org workspace

Start with the [calibration notebook](examples/org-workspace/README.md). Build the local example, then open the generated `index.html`. Change a reading, jump from the table to its equation, capture an action and export a static copy. All edits live in the tab until you download the Org file.

Pick the smallest part your host needs. These entry points are optional. The base import keeps the existing tool frames and reference format.

| Task | Import from `@wb/research-ui/` | What your application supplies |
|---|---|---|
| Read headings, follow a named equation, plan folds or prepare an entry | [org-tools](src/org-workspace/tools.d.ts) | Source text, an editor, the local clock and path rules |
| Read and annotate one editor snapshot | [org-reader](src/org-workspace/OrgReader.tsx) with `styles.css` and `org-reader.css` | Identity, version checks, change events and explicit transfers |
| Insert a listing, capture a task or combine selected files in an agenda | [org-dialogs](src/org-workspace/dialogs.d.ts) | Accessible registrations, target checks, user confirmation and verified saves |
| Create a static reading copy | [org-export](src/org-workspace/export.d.ts) | Content choices and any authorized PNG images |
| Preview the copy before download or print | [org-print](src/org-workspace/print-dialog.d.ts) | An editor freshness check, explicit download and print actions |

A Jupyter adapter can supply a file manager and editor. The [example host](examples/org-workspace/desk.tsx) supplies a text area and one document. Neither changes the shared parser. See the [workspace contract](docs/CONTRACT.org#org-workspace) for input limits and refusal cases.

## Reuse a tool frame

Use `ToolFrame` for a title, host commands, notices, content and a footer. Use `OrgToolFrame` for the reader, annotation filter, range-based discussion and a draft composer. The app supplies `commentsAt`, `onModeChange` and the command handlers. It keeps the document version, drafts and storage. Use `atPassage` to place a draft after checking its exact quote. A stale draft stays separate. See [the frame contract](docs/CONTRACT.org#tool-frame).

## Use from a React/TypeScript application

Copy/install this local source package with React 18 or 19 and your TypeScript
bundler. MathJax is pinned to 3.2.2 and bundled from local package modules; no CDN
or runtime package autoload is enabled.

```tsx
import {OrgViewer, MathText, type ReferenceDraft} from "@wb/research-ui";
import "@wb/research-ui/styles.css";

function Reader({text, version}: {text: string; version: string}) {
  const select = (draft: ReferenceDraft) => {
    // Your application previews/persists this source-bound draft through its API.
    // Selection itself grants no permission to transmit data or execute code.
  };
  return <OrgViewer text={text} objectId="approved-document" sourceVersion={version}
    onSelect={select} initialMode="rendered"/>;
}

const message = <MathText text={"A reference relation is $F=\\zeta U$."}/>;
```

`OrgViewer` supports headings, native `CUSTOM_ID`/`ID`, TODO markers/tags, paragraphs,
Org links and emphasis, nested lists/checkboxes, tables, property drawers, captions,
comment/quote blocks, inert code/export blocks and equations. Native
details elements fold headings/drawers. Read/Source tabs, bounded source search,
line-number/shift-click selection and exact text-range selection retain source
coordinates. Text positions are LF Unicode code points; DOM UTF-16 indices are
converted and quotes retain the selected original source (including intervening
Org syntax). Unmappable rendered selections fall back visibly to source lines. Equation clicks select the whole original TeX expression.
Unsupported Org constructs remain visible source text rather than executing.
It is not a complete Emacs Org exporter. Existing read-only behavior remains the
default. `onSaveSource(text, version)` enables the consuming application's
version-checked source editor; this package has no filesystem write operation.
Rejected saves retain the draft, Ctrl/Cmd Enter saves, and `onDirtyChange` plus
a before-unload guard let the application protect navigation with unsaved text.

`focusLocator` reveals a validated saved line/equation reference without emitting
a new selection. Supply `focusSourceVersion` when navigating a persisted reference;
a mismatch is reported instead of silently moving it to current text. The backend
must still validate authorization, version, native IDs, bounds and selected quote.

Math output uses fixed safe TeX packages, bounded explicit macros, visible unsupported
macro diagnostics and an allowlisted SVG-to-React tree. Original LaTeX, delimiters,
source lines and deterministic IDs are retained. `MathDocumentProvider` supplies
shared label/ref context across separate fragments, as the Org viewer does.
`MathText` renders escaped prose plus math; it is not a raw HTML or Markdown engine.
See the contract for supported delimiters, references and exact ID algorithm.

## Injected navigation and inline annotation

`onFollowLink(target)` delegates file/id/internal references to the application;
local `file:` targets never become browser `file://` links. External HTTP(S)/mailto
links are explicit user navigation. Unsafe schemes remain visible diagnostics.
`resolveAsset(target)` may return only an authorized same-origin image URL; the
application owns path scopes, symlink refusal and access control. No external
image is loaded automatically.

`onAnnotate(draft)` opens an application-owned inline composer on double-click of
a paragraph, heading or whole equation. Precise text selection exposes Add Comment
and Ctrl/Cmd Alt M; per-region Comment buttons provide keyboard alternatives.
`renderAnnotations({lineStart,lineEnd,heading})` places persistence-backed comments
after each source block and heading line. The application owns storage, status,
replies/AI context and stale anchoring; annotation text is separate inert data.

## Shared selection and theme

`makeLineReference`, `makeTextReference`, `makeObjectReference`, `makeSlideReference` and
`makeEquationReference` create API-neutral drafts. `mergeReferenceIds`,
`writeReferenceDrag` and `readReferenceDrag` carry bounded opaque reference IDs
under `application/x-wb-reference-ids`; arbitrary text/plain drops are ignored.
They neither authorize an ID nor attach context to a provider automatically.

`paper-and-ink.tokens.json` is the color owner. `tools/generate_theme.py` generates
only namespaced `--wb-*` CSS variables. Selected colors came from the researcher's
own site under the current instruction; no website content, images, font or layout
was copied. `resolvedMathConfig(macros)` returns the actual serializable engine,
version, packages, limits and validated macro configuration for reproducibility.

## Check an independently staged copy

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run typecheck
npm test
```

Use a copied child or application staging tree so node_modules/build output stays
outside maintained source. Tests exercise source/line/ID preservation, inert HTML,
reference drag boundaries, real MathJax SVG/forward references, macro restrictions
and finite input rejection. Browser interaction and backend authorization are
separate consuming-application checks. Public fixtures are synthetic only.

New generic code is MIT. MathJax and its
dependencies retain their own terms and notices. Local preparation does not
authorize publication or certify hostile-input security.
