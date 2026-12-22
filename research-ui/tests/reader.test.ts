import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {OrgViewer, parseOrg, headingForLines, sourceLines, makeLineReference,
  makeObjectReference, makeSlideReference, mergeReferenceIds, readReferenceDrag,
  writeReferenceDrag, REFERENCE_DRAG_TYPE} from "../src/index";

test("Org headings retain native IDs, nested ranges, TODO and original line locations", () => {
  const text = "#+title: Synthetic\n* TODO Parent :science:\n:PROPERTIES:\n:CUSTOM_ID: parent-id\n:END:\nText\n** DONE Child\n:PROPERTIES:\n:ID: child-id\n:END:\nChild text\n* Next\nFinal";
  const parsed = parseOrg(text);
  assert.equal(parsed.title, "Synthetic"); assert.equal(parsed.sections.length, 2);
  assert.equal(parsed.headings[0].id, "parent-id"); assert.equal(parsed.headings[0].todo, "TODO");
  assert.deepEqual(parsed.headings[0].tags, ["science"]); assert.equal(parsed.headings[0].lineEnd, 11);
  assert.equal(parsed.headings[1].referenceHeadingId, "child-id"); assert.equal(parsed.headings[1].lineStart, 7);
  assert.equal(parsed.headings[2].id, "heading-l12");
  assert.equal(headingForLines(parsed, 11)?.id, "child-id");
});

test("Source/example/export bodies and property directives remain inert blocks", () => {
  const text = "* Real\n#+begin_src python :results html\n* Not a heading\nprint('never run')\n#+end_src\n#+INCLUDE: /private/never-read\n#+CALL: never-execute()\n#+begin_export html\n<script>danger()</script>\n#+end_export";
  const parsed = parseOrg(text);
  assert.equal(parsed.headings.length, 1);
  assert.equal(parsed.headings[0].blocks.filter(block => block.kind === "source").length, 2);
  assert.equal(parsed.headings[0].blocks.filter(block => block.kind === "keyword").length, 2);
  assert.match(parsed.headings[0].blocks[0].body!, /\* Not a heading/);
});

test("Table rows, drawers, custom TODO keywords and malformed blocks preserve source", () => {
  const text = "#+TODO: IDEA(i) | ACCEPTED(a)\n* IDEA Work\n:PROPERTIES:\n:CUSTOM_ID: repeated\n:END:\n| A | B |\n|---+---|\n| 1 | 2 |\n* ACCEPTED Other\n:PROPERTIES:\n:CUSTOM_ID: repeated\n:END:\n#+begin_example\nraw";
  const parsed = parseOrg(text);
  assert.equal(parsed.headings[0].todo, "IDEA"); assert.equal(parsed.headings[1].todo, "ACCEPTED");
  assert.equal(parsed.headings[0].referenceHeadingId, undefined); assert.equal(parsed.headings[0].id, "heading-l2");
  const table = parsed.headings[0].blocks.find(block => block.kind === "table")!;
  assert.equal(table.rows!.length, 3); assert.equal(table.rows![1].separator, true);
  assert.deepEqual(table.rows![2].cells, ["1", "2"]);
  assert.ok(parsed.warnings.some(warning => warning.includes("Duplicate")));
  assert.ok(parsed.warnings.some(warning => warning.includes("Unclosed example")));
});

test("Python-compatible line splitting and exact canonical source quotes preserve CRLF blanks", () => {
  const text = "first\r\n\r\nthird\r\n";
  assert.deepEqual(sourceLines(text), ["first", "", "third"]);
  assert.deepEqual(sourceLines(""), []); assert.deepEqual(sourceLines("\n"), [""]);
  assert.deepEqual(makeLineReference("doc-one", "raw-version", text, 1, 3, "native-id"), {
    object_id: "doc-one", source_version: "raw-version",
    locator: {line_start: 1, line_end: 3, heading_id: "native-id"}, quote: "first\n\nthird"});
  for (const [start, end] of [[0, 1], [2, 1], [1, 4], [1.5, 2]]) assert.throws(() => makeLineReference("doc", "v", text, start, end));
  assert.deepEqual(makeObjectReference("object", "v").locator, {});
  assert.deepEqual(makeSlideReference("publication", "v", "slide-one").locator, {slide_id: "slide-one"});
});

test("Rendered Org emits escaped text and generated SVG only, never source HTML or remote links", () => {
  const text = "* Safe\n<img src=\"https://example.invalid/private.png\" onerror=\"danger()\">\n\n#+begin_export html\n<script>danger()</script>\n#+end_export\n\n| name | value |\n|------+-------|\n| <iframe src=x> | 1 |";
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text, objectId: "synthetic", sourceVersion: "v1"}));
  assert.ok(html.includes("&lt;img")); assert.ok(html.includes("&lt;script&gt;"));
  assert.match(html, /<table class="wb-org-resizable-table"[^>]*>/);
  assert.ok(html.includes("&lt;iframe src=x&gt;"));
  assert.doesNotMatch(html, /<(?:script|iframe|img)\b/i);
  assert.doesNotMatch(html, /<a[^>]+href=/i);
});

test("Source mode preserves selectable original lines without executing included content", () => {
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text: "* Heading\n\nsource <b>text</b>\n", objectId: "source", sourceVersion: "version-1", initialMode: "source"}));
  assert.ok(html.includes('data-source-line="3"')); assert.ok(html.includes("source &lt;b&gt;text&lt;/b&gt;"));
  assert.doesNotMatch(html, /<b>text<\/b>/);
});

test("Math in headings, table cells and lists keeps document-wide occurrence IDs", () => {
  const text = "* Heading $q$\n| quantity | $q$ |\n- Another $q$\n";
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text, objectId: "math-doc", sourceVersion: "v1"}));
  const ids = [...html.matchAll(/data-equation-id="([^"]+)"/g)].map(match => match[1]);
  assert.deepEqual(ids, ["tex:f40c425c:1", "tex:f40c425c:2", "tex:f40c425c:3"]);
  assert.equal(new Set(ids).size, 3);
});

test("Reference drag carries opaque IDs only and does not accept arbitrary text/plain drops", () => {
  const values = new Map<string, string>();
  const transfer = {setData: (type: string, value: string) => values.set(type, value), getData: (type: string) => values.get(type) ?? ""};
  writeReferenceDrag(transfer, ["ref-one", "ref-two", "ref-one"]);
  assert.deepEqual(readReferenceDrag(transfer), ["ref-one", "ref-two"]);
  assert.deepEqual(mergeReferenceIds(["ref-one"], ["ref-two", "ref-one"]), ["ref-one", "ref-two"]);
  values.clear(); values.set("text/plain", "https://example.invalid/private"); assert.deepEqual(readReferenceDrag(transfer), []);
  for (const raw of ["not-json", "[1]", '["bad\\ncontrol"]', JSON.stringify(Array(129).fill("x"))]) {
    values.set(REFERENCE_DRAG_TYPE, raw); assert.deepEqual(readReferenceDrag(transfer), []);
  }
});

test("Paper & Ink CSS is exactly generated from the selected JSON color owner", () => {
  const tokens = JSON.parse(fs.readFileSync(new URL("../paper-and-ink.tokens.json", import.meta.url), "utf8"));
  assert.equal(tokens.colors.paper, "#faf9f5"); assert.equal(tokens.colors.ink, "#182e36"); assert.equal(tokens.colors.accent, "#28656a");
  const expected = "/* Generated from paper-and-ink.tokens.json by tools/generate_theme.py. */\n:root {\n" +
    Object.entries(tokens.colors).map(([name, color]) => `  --wb-${name}: ${color};\n`).join("") + "}\n";
  assert.equal(fs.readFileSync(new URL("../src/paper-and-ink.css", import.meta.url), "utf8"), expected);
});

import {questionRange,evidence} from '../src/org-workspace/notes';
import {makeTextReference,makeEquationReference,extractEquations} from '../src/index';

test('Passage questions are opt-in and reference a heading line separately from its body',()=>{
  const view={text:'* Alpha\nLine one\nLine two\n* Next',objectId:'doc',sourceVersion:'v',onAnnotate:()=>{}};
  const render=()=>renderToStaticMarkup(React.createElement(OrgViewer,view));
  assert.doesNotMatch(render(),/data-wb-ask/);
  const html=renderToStaticMarkup(React.createElement(OrgViewer,{...view,onAsk:()=>{throw Error('Explicit actions only');}}));
  assert.match(html,/Add comment on source lines 1[^>]*>Comment<\/button><button[^>]*Ask AI about source lines 1"/);
  assert.match(html,/Ask AI about source lines 2 through 3/);
  assert.doesNotMatch(html,/Ask AI about source lines 1 through/);
});

test('The selected occurrence, original TeX and Unicode characters keep editor positions',()=>{
  const text='* One 📎\n반복\n* Two\n반복 and \\(x^2\\) then \\(x^2\\)\n';
  const s={text,id:'doc',name:'reader.org',version:'a'},i=text.lastIndexOf('반복');
  const range=makeTextReference('doc','a',text,i,i+2);
  assert.deepEqual(questionRange(s,range),{from:i,to:i+2});
  const line=makeLineReference('doc','a',text,4,4);
  assert.deepEqual(questionRange(s,line),{from:i,to:text.length-1});
  const eq=makeEquationReference('doc','a',extractEquations(text,{format:'org'})[1]);
  assert.deepEqual(questionRange(s,eq),{from:text.lastIndexOf('\\('),to:text.length-1});
  for(const ref of [{...range,quote:'!'}, {...range,source_version:'b'}, {...range,object_id:'x'},
    {...eq,quote:'x^3'}, {...line,locator:{line_start:2,line_end:5}}])assert.throws(()=>questionRange(s,ref));
  const large='x'.repeat(17000);
  const wide=makeLineReference('doc','a',large,1,1), snapshot={...s,text:large};
  assert.throws(()=>evidence(snapshot)(wide));
  assert.equal(questionRange(snapshot,wide).to,large.length);
  assert.throws(()=>questionRange(s,{...line,quote:'y'.repeat(131073)}));
});

test('Direct sends require a second host capability and never fire during render',()=>{
  const text='* One\nA visible paragraph\nwith two lines.\n* Two\n:PROPERTIES:\n:ID: secret\n:END:\n# A folded note';
  const base={text,objectId:'doc',sourceVersion:'v'};
  const refuse=()=>{throw Error('Explicit sends only');};
  const render=(options:Partial<React.ComponentProps<typeof OrgViewer>>)=>
    renderToStaticMarkup(React.createElement(OrgViewer,{...base,...options}));
  assert.doesNotMatch(render({}),/data-wb-send/);
  assert.doesNotMatch(render({onAsk:refuse}),/data-wb-send/);
  const html=render({onAsk:refuse,onSend:refuse,onAnnotate:refuse});
  assert.match(html,/Send source lines 1 to AI/);
  assert.match(html,/Send source lines 2 through 3 to AI/);
  assert.match(html,/Send source lines 4 to AI/);
  assert.doesNotMatch(html,/Send source lines [5-8]/);
  assert.match(html,/>Preview…</);
  assert.match(render({onSend:refuse,sendDisabled:true}),/data-wb-send="passage" disabled/);
});

test("Org questions and fixed-width replies are literal. A printed copy needs explicit question inclusion", async () => {
  const {plan,printHTML} = await import('../src/org-workspace/export.js');
  const body = "Confidential question <img src=x onerror=bad> [[file:private.png]]";
  const picture = "wb-fig-810c69b6-e5d7-434b-8018-272caef21962-1.png";
  const text = ["* A","#+name: first","#+begin_ai",body,"#+end_ai","","#+RESULTS: first",
    ": 1  2",": <script>bad()</script>",": [[file:unsent.png]]","[[file:"+picture+"]]","# wb-result "+"a".repeat(64),
    "* Hidden :noexport:","#+begin_ai","Omitted question","#+end_ai",""].join("\r\n");
  const read = renderToStaticMarkup(React.createElement(OrgViewer,{text,objectId:"test",sourceVersion:"7"}));
  assert(read.includes("AI question") && read.includes("AI response") && read.includes("Result checksum"));
  assert(read.includes("1  2\n&lt;script&gt;bad()&lt;/script&gt;\n[[file:unsent.png]]"));
  assert(read.includes(picture) && !read.includes("<script>") && !read.includes("<img src=x"));
  const doc = plan(text,"x.org",(_,f)=>f);
  assert.deepEqual(doc.files,[picture]);
  assert.equal(doc.questions,true);
  for(const code of [true,false]){
    const html = printHTML(doc,{title:"Page",code}).html;
    assert(!html.includes("Confidential question") && !html.includes("Omitted question") && html.includes("AI response"));
    assert(html.includes("1  2\n&lt;script&gt;bad()&lt;/script&gt;\n[[file:unsent.png]]") && !html.includes("<script>"));
  }
  const include = printHTML(doc,{title:"Page",questions:true}).html;
  assert(include.includes("Confidential question &lt;img") && !include.includes("Omitted question"));
  assert(!include.includes("<img src=x") && !include.includes("wb-result "));
  assert.equal(plan("#+begin_ai\nIncomplete question","x.org").questions,false);
});
