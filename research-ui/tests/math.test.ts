import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {extractEquations, fnv1aUtf8, makeEquationReference, MathText, OrgViewer, renderMathDocument, resolvedMathConfig, validateMathMacros, type SafeSvgNode} from "../src/index";

function descendants(node: SafeSvgNode | string | null): SafeSvgNode[] {
  return !node || typeof node === "string" ? [] : [node, ...node.children.flatMap(descendants)];
}
test("Equation fixture pins original TeX, source lines, labels, repeated occurrences and UTF8 hashes", () => {
  const text = fs.readFileSync(new URL("fixtures/org-math.org", import.meta.url), "utf8");
  const expected = JSON.parse(fs.readFileSync(new URL("fixtures/org-math.expected.json", import.meta.url), "utf8"));
  assert.deepEqual(extractEquations(text), expected.equations);
  assert.equal(fnv1aUtf8(""), "811c9dc5"); assert.equal(fnv1aUtf8("a"), "e40c292c");
  assert.equal(fnv1aUtf8("응력"), expected.fnv_vectors.korean);
  assert.equal(expected.equations.length, 7);
});

test("CRLF, escaped dollars, inline text fences and duplicate labels keep exact identity", () => {
  const text = "Escaped \\$price. $a$\r\n\\[\r\nx=1\r\n\\]\r\n";
  const equations = extractEquations(text);
  assert.equal(equations.length, 2); assert.equal(equations[1].latex, "\r\nx=1\r\n");
  assert.equal(equations[1].lineStart, 2); assert.equal(equations[1].lineEnd, 4);
  assert.equal(makeEquationReference("doc", "opaque-raw-hash", equations[1]).quote, "\r\nx=1\r\n");
  assert.equal(extractEquations("```python\n'$fake$'\n```\n$real$", {format: "text"}).length, 1);
  const duplicate = extractEquations("$$a\\label{eq:x}$$\n$$b\\label{eq:x}$$");
  assert.ok(duplicate.every(equation => equation.id.startsWith("tex:") && equation.diagnostics.length > 0));
});

test("Org comment mathematics remains inert and cannot change visible equation identity", () => {
  const text = "#+begin_comment\n\\begin{equation}\nx=1\\label{source-equation}\n\\end{equation}\n#+end_comment\n\n* Actual source\n\\begin{equation}\nx=1\\label{source-equation}\n\\end{equation}\n";
  const equations = extractEquations(text);
  assert.deepEqual(equations.map(({id,lineStart,lineEnd}) => ({id,lineStart,lineEnd})), [{id:"label:source-equation",lineStart:8,lineEnd:10}]);
  const html = renderToStaticMarkup(React.createElement(OrgViewer, {text,objectId:"comment-equation",sourceVersion:"raw-v"}));
  const visibleIds = [...html.matchAll(/data-equation-id="([^"]+)"/g)].map(match => match[1]);
  assert.deepEqual(visibleIds, ["label:source-equation"]);
  assert.match(html, /Org comment · inert source/);
  assert.equal(extractEquations("#+BEGIN_COMMENT\n$hidden$\n").length,0);
});

test("Actual pinned local MathJax outlines inline/display/aligned math and resolves forward labels", () => {
  const equations = extractEquations("Forward $\\eqref{eq:test}$\n\\begin{equation}\nx=1\\label{eq:test}\n\\end{equation}\n\\begin{align}a&=b\\\\c&=d\n\\end{align}");
  const rendered = renderMathDocument(equations);
  assert.equal(rendered.size, 3);
  for (const equation of equations) {assert.ok(rendered.get(equation.id)!.tree); assert.deepEqual(rendered.get(equation.id)!.diagnostics, []);}
  const glyphs = descendants(rendered.get(equations[0].id)!.tree).map(node => node.attributes["data-c"]).filter(Boolean);
  assert.deepEqual(glyphs, ["28", "31", "29"]); // Actual SVG glyphs for (1), not ?? or a fake placeholder.
});

test("Configured safe macros render reproducibly and recursive/unsafe definitions are refused", () => {
  const macros = {RR: "\\mathbb{R}", vect: ["\\boldsymbol{#1}", 1] as [string, number]};
  const config = resolvedMathConfig(macros);
  assert.equal(config.version, "3.2.2"); assert.equal(config.remote_loading, false); assert.deepEqual(config.macros, macros);
  const equation = extractEquations("$\\vect{x}\\in\\RR$")[0];
  const rendered = renderMathDocument([equation], macros).get(equation.id)!;
  assert.ok(rendered.tree); assert.deepEqual(rendered.diagnostics, []);
  for (const invalid of [{cycle: "\\cycle"}, {a: "\\b", b: "\\a"}, {unsafe: "\\href{https://example.invalid}{x}"}, {x: ["#2", 1]}]) {
    assert.throws(() => validateMathMacros(invalid as never));
  }
});

test("Unsafe TeX and external/embed commands preserve source and never produce unsafe SVG", () => {
  for (const latex of ["\\href{javascript:danger()}{x}", "\\require{html}", "\\includegraphics{https://example.invalid/image}", "\\def\\a{\\a}\\a"]) {
    const equation = extractEquations(`$$${latex}$$`)[0];
    const rendered = renderMathDocument([equation]).get(equation.id)!;
    assert.equal(rendered.tree, null); assert.ok(rendered.diagnostics.some(message => message.includes("disabled")));
    assert.equal(equation.latex, latex);
  }
  const html = renderToStaticMarkup(React.createElement(MathText, {text: "Text <img src=x> and $x^2$."}));
  assert.ok(html.includes("&lt;img")); assert.ok(html.includes("<svg")); assert.doesNotMatch(html, /<img\b/);
});

test("Unknown macros and oversized inputs have visible diagnostics without losing original TeX", () => {
  const unknown = extractEquations("$\\notARealCommand{x}$")[0];
  assert.ok(renderMathDocument([unknown]).get(unknown.id)!.diagnostics.some(message => message.includes("Unsupported macro")));
  const tooLarge = extractEquations("$$" + "x".repeat(16001) + "$$")[0];
  const rendered = renderMathDocument([tooLarge]).get(tooLarge.id)!;
  assert.equal(rendered.tree, null); assert.ok(rendered.diagnostics.some(message => message.includes("finite bound")));
  assert.equal(tooLarge.latex.length, 16001);
});

test("SVG output contains only inert elements/attributes and document-local references", () => {
  const equations = extractEquations("\\begin{equation}x=1\\label{eq:safe}\\end{equation}\n$\\eqref{eq:safe}$");
  const first = renderMathDocument(equations), second = renderMathDocument(equations);
  for (const equation of equations) for (const node of descendants(first.get(equation.id)!.tree)) {
    assert.ok(!["script", "foreignObject", "image", "iframe"].includes(node.tag));
    for (const [name, value] of Object.entries(node.attributes)) {
      assert.ok(!name.startsWith("on")); assert.notEqual(name, "style");
      if (name === "href" || name === "xlink:href") assert.ok(value.startsWith("#wbm"));
    }
  }
  const idsA = descendants(first.get(equations[0].id)!.tree).map(node => node.attributes.id).filter(Boolean);
  const idsB = descendants(second.get(equations[0].id)!.tree).map(node => node.attributes.id).filter(Boolean);
  assert.ok(idsA.length > 0); assert.ok(idsA.every(id => !idsB.includes(id)));
});

test("TeX delimiters keep the leading slash in MathJax's lookup table", () => {
  const sources = ["$\\langle r^2 \\rangle = 6Dt$", "$\\left\\lfloor x\\right\\rfloor$"];
  for (const text of sources) {
    const [equation] = extractEquations(text);
    const result = renderMathDocument([equation]).get(equation.id)!;
    assert.ok(result.tree);
    assert.deepEqual(result.diagnostics, []);
  }
});
