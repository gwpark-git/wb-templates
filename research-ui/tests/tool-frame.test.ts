import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {OrgToolFrame, atPassage, makeLineReference} from "../src/index";

const text = "* Observations\nA measured value.\n** Questions\nWhich units?";
const reference = makeLineReference("note", "rev", text, 2, 2);
const view = {caption:"Reading", text, objectId:"note", sourceVersion:"rev"};
test("A passage remains bound to its object, version and containing range", () => {
  const block = {lineStart:1, lineEnd:2};
  assert(atPassage(reference, "note", "rev", block));
  assert(!atPassage(reference, "note", "rev2", block));
  assert(!atPassage(reference, "other", "rev", block));
  assert(!atPassage(reference, "note", "rev", {lineStart:3, lineEnd:4}));
});
test("A host provides controls and comments without delegating writes", () => {
  const frame = {...view, commands:"Refresh source", commentsAt:() => ["<one>"], footer:"End of preview",
    composer:{reference, content:"Edit this passage"}};
  const shown = renderToStaticMarkup(React.createElement(OrgToolFrame, frame));
  assert.match(shown, /Refresh source/);
  assert.match(shown, /&lt;one&gt;/);
  assert.equal(shown.split("Edit this passage").length, 2);
  assert.match(shown, /End of preview/);
  const hidden = renderToStaticMarkup(React.createElement(OrgToolFrame,{...frame,annotationMode:"hidden"}));
  assert.doesNotMatch(hidden, /&lt;one&gt;/);
  const stale = renderToStaticMarkup(React.createElement(OrgToolFrame,{...frame,sourceVersion:"new"}));
  assert.match(stale, /Source changed/);
  assert.equal(stale.split("Edit this passage").length, 2);
});
