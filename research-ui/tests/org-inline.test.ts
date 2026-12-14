import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {OrgViewer, parseOrg, parseOrgInline, orgLinkKind, makeTextReference} from "../src/index";

test("Org prose links and emphasis render as escaped semantic content with source positions", () => {
  const text = "* TODO Review :research:\n*bold* /italic/ _underline_ +old+ =code= ~literal~\n\n[[file:notes/model%20one.org::*Equation][Model]]\n[[javascript:alert(1)][Unsafe]]\n<<local-target>>\n\n| name | value |\n|------+-------|\n| *value* | $q$ |";
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text, objectId: "doc", sourceVersion: "v", onFollowLink: () => {}}));
  for (const tag of ["strong", "em", "u", "s", "code"]) assert.match(html, new RegExp(`<${tag}(?:>| )`));
  assert.match(html, /data-org-link="file:notes\/model%20one.org::\*Equation"/);
  assert.match(html, /data-org-target="local-target"/);
  assert.match(html, /unsupported link/); assert.doesNotMatch(html, /href="javascript:/);
  const tokens = parseOrgInline("A *bold* and [[file:a.org][label]].", 17);
  const bold = tokens.find(value => value.kind === "bold")!;
  assert.equal(bold.start, 20); assert.equal(bold.end, 24);
  assert.equal(tokens.find(value => value.kind === "link")!.children![0].start, 44);
});

test("Workspace links stay delegated and unsupported schemes never become browser navigation", () => {
  assert.equal(orgLinkKind("file:../notes/a%20b.org::#anchor"), "workspace");
  assert.equal(orgLinkKind("id:note-id"), "workspace"); assert.equal(orgLinkKind("#local"), "workspace");
  for (const target of ["file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "//remote.invalid/x"]) assert.equal(orgLinkKind(target), "unsupported");
  assert.equal(orgLinkKind("https://example.invalid/manual"), "external");
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text: "[[file:image.png]]", objectId: "doc", sourceVersion: "v"}));
  assert.doesNotMatch(html, /<(?:img|a)\b/); assert.match(html, /navigation is not connected/);
});

test("Exact sentence references count Unicode code points over LF while keeping source line identity", () => {
  const text = "* Context\r\nA 😀 prefix. Exact sentence 한글. Next sentence.\r\n";
  const start = text.indexOf("Exact"), end = text.indexOf(" Next");
  const draft = makeTextReference("doc", "raw-v", text, start, end, "context-id");
  assert.equal(draft.quote, "Exact sentence 한글.");
  assert.deepEqual(draft.locator, {line_start: 2, line_end: 2, text_start: [...text.slice(0, start).replace(/\r\n/g, "\n")].length,
    text_end: [...text.slice(0, end).replace(/\r\n/g, "\n")].length, heading_id: "context-id"});
  for (const [a,b] of [[-1,1],[1,1],[3,2],[0,text.length+1]]) assert.throws(() => makeTextReference("doc", "v", text, a, b));
  const boundary = makeTextReference("doc", "v", "First.\r\nSecond.", 0, 8);
  assert.equal(boundary.quote, "First.\n");
  assert.deepEqual(boundary.locator, {line_start:1,line_end:1,text_start:0,text_end:7});
});

test("Nested list and comment/quote source structure are preserved without code execution", () => {
  const text = "* Reading\n- Parent\n  - Nested\n    continuation\n- [X] Complete\n\n#+begin_comment\n<script>never()</script>\n#+end_comment\n\n#+begin_quote\nQuoted *content*.\n#+end_quote\n\n#+CAPTION: Figure description\n[[file:figure.png]]\n#+INCLUDE: unsafe.org";
  const parsed = parseOrg(text), blocks = parsed.headings[0].blocks;
  assert.equal(blocks.find(value => value.kind === "list")!.lineEnd, 5);
  assert.ok(blocks.some(value => value.kind === "comment")); assert.ok(blocks.some(value => value.kind === "quote"));
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text, objectId: "doc", sourceVersion: "v"}));
  assert.match(html, /<li[^>]*>.*Parent.*<ul>/s); assert.match(html, /<blockquote>/);
  assert.match(html, /wb-org-caption/); assert.match(html, /&lt;script&gt;never/);
  assert.doesNotMatch(html, /<script\b/); assert.match(html, /#\+INCLUDE: unsafe.org/);
});

test("Annotation slots follow each source block/heading and source editing is an injected capability", () => {
  const slots: Array<[number,number]> = [];
  const props = {text: "* Heading\nParagraph.\n\n| A | B |\n", objectId: "doc", sourceVersion: "v", onAnnotate: () => {},
    renderAnnotations: (range: {lineStart:number;lineEnd:number}) => {slots.push([range.lineStart,range.lineEnd]); return React.createElement("aside", {}, "Annotation slot");}};
  const html = renderToStaticMarkup(React.createElement(OrgViewer, props));
  assert.deepEqual(slots, [[1,1],[2,2],[4,4]]); assert.equal((html.match(/Annotation slot/g)||[]).length, 3);
  assert.match(html, /Add comment on source lines 2/);
  const editor = renderToStaticMarkup(React.createElement(OrgViewer, {...props, initialMode: "source", onSaveSource: async () => {}}));
  assert.match(editor, /aria-label="Edit Org source"/); assert.match(editor, /Save source/);
  const readonly = renderToStaticMarkup(React.createElement(OrgViewer, {...props, initialMode:"source"}));
  assert.doesNotMatch(readonly, /<textarea/); assert.match(readonly, /wb-org-source-lines/);
});
