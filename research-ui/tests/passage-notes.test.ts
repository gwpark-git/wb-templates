import {test} from 'node:test';
import assert from 'node:assert/strict';
import {makeTextReference} from '../src/index';
import {evidence, encodeNotes, mergeNotes, quotation} from '../src/org-workspace/notes';

const doc={id:"sample",version:'3'.repeat(64),text:"* Scope\n한글 🪐 value `test`\n",name:"sample.org"};
const ref=makeTextReference(doc.id,doc.version,doc.text,8,doc.text.length-1);
const note={id:"edc2c27a-e31c-46c7-bac2-730aa5138f54",body:"Compare units.",resolved:false,ref,time:new Date(0).toISOString()};
const check=evidence(doc);
test("Unicode and literal citation with a source edition",()=>{
  assert.equal(check(ref).quote,"한글 🪐 value `test`");
  const citation=quotation(doc,ref);
  assert(citation.includes(doc.version)&&citation.includes('> ```text\n> 한글 🪐 value'));
  assert.throws(()=>check({...ref,quote:"한글"}));
  assert.throws(()=>check({...ref,source_version:"v1"}));
});
test("A mixed download restores matching notes without moving any stale note",()=>{
  const other={...note,id:'aec2c27a-e31c-46c7-bac2-730aa5138f54',ref:{...ref,source_version:"2".repeat(64)}};
  assert.throws(()=>mergeNotes(encodeNotes([other]),[],check,doc));
  const result=mergeNotes(encodeNotes([other,note]),[note],check,doc);
  assert.deepEqual(result,{notes:[note],skipped:1});
  assert.throws(()=>mergeNotes(encodeNotes([{...note,body:"changed"}]),[note],check,doc));
  assert.throws(()=>mergeNotes(encodeNotes([note,{...note,ref:{...ref,quote:"bad"}}]),[],check,doc));
});
