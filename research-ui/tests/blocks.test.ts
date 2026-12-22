import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {parseOrg} from '../src/org-workspace/tools.js';
import {headingPlan,structurePlan,bindBlock,moveBlock,matchBlock,resultPlan,blockFold,blockLocation,inspectNotes,editNote,type EditPlan} from '../src/org-workspace/research.js';

const hash=async (s:string)=>createHash('sha256').update(s).digest('hex');
const apply=(s:string,p:EditPlan)=>s.slice(0,p.from)+p.insert+s.slice(p.to);
const ai='#+name: ask\n#+begin_ai\n  첫 질문 🌿\nWhat is x?  \n#+end_ai';
const py='#+name: test\n#+begin_src python :session wb :results output\nprint(2)\n#+end_src';

test('Direct insertion puts point on a blank body or the language slot, in an ordinary Org file',()=>{
  for(const [k,word,wanted] of [['ai','ai','#+begin_ai\n'],['py','python','#+begin_src python '],['s','src','#+begin_src '],['plot','plot','#+begin_src python ']] as const){
    const text='* Here\n<'+k+'\n* Next\n',from=text.indexOf('<');
    const p=structurePlan(text,from,from+1+k.length,word,{abbrev:true}),end=apply(text,p);
    assert(end.startsWith('* Here\n#+')&&end.endsWith('\n* Next\n'));
    assert.equal(end.includes('<'+k),false);
    assert.equal(parseOrg(end).warnings.length,0);
    assert(end.includes(wanted));
    if(k==='s')assert(end.slice(0,p.cursor).endsWith('#+begin_src '));
    else if(k==='plot')assert(end.slice(p.cursor).startsWith('import matplotlib.pyplot as plt'));
    else assert(end.slice(p.cursor).startsWith('\n#+end_'));
  }
  const empty=structurePlan('',0,0,'python');
  assert(empty.insert.slice(empty.cursor).startsWith('\n#+end_src'));
  assert(!empty.insert.includes('print'));
  const two=apply(empty.insert,structurePlan(empty.insert,empty.cursor,empty.cursor,'python'));
  assert.equal(parseOrg(two).preamble.filter(b=>b.kind==='source').length,2);
  assert.match(two,/^#\+name: py-2$/m);
});

test('Wrap a selected region without losing text or silently treating a structure as code',()=>{
  const text='* Essay\n둘째 문단?\n* Next',start=text.indexOf('둘째');
  const end=apply(text,structurePlan(text,start,text.indexOf('* Next'),'ai'));
  assert.equal(end,'* Essay\n#+name: ai\n#+begin_ai\n둘째 문단?\n#+end_ai\n* Next');
  assert.throws(()=>structurePlan(text,0,text.length,'ai'));
  assert.throws(()=>structurePlan(py,py.indexOf('print'),py.indexOf('print')+4,'python'));
  assert.throws(()=>structurePlan('#+begin_src python\n<ai\n#+end_src',19,22,'ai',{abbrev:true}));
  assert.throws(()=>structurePlan(py,0,0,'ai'));
  const h='* A\n:PROPERTIES:\n:ID: q\n:END:\n* More';
  assert(apply(h,structurePlan(h,1,1,'python')).startsWith('* A\n:PROPERTIES:\n:ID: q\n:END:\n'));
});

test('Bind exactly the Unicode question, including whitespace, and replace only its intact inert answer',async()=>{
  const text='* A\n'+ai+'\n* B\n';
  const a=await bindBlock(text,text.indexOf('ask'),hash);
  assert.equal(a.kind,'ai');assert.equal(a.code,'  첫 질문 🌿\nWhat is x?  ');
  assert.equal(text.slice(a.bodyFrom,a.bodyTo),a.code);
  const once=apply(text,await resultPlan(text,a,'* TODO answer\n#+begin_src python\nprint(12)\n#+end_src\n[[file:bad]]',[],hash));
  assert.equal(parseOrg(once).headings.length,2);
  assert(!once.includes('[[file:'));
  assert.equal(blockLocation(once,once.indexOf('print')),null);
  const b=await bindBlock(once,once.indexOf('🌿'),hash);
  const again=apply(once,await resultPlan(once,b,'Done',[],hash));
  assert.equal(again.split('#+RESULTS:').length,2);
  assert(again.includes('#+RESULTS: ask\n: Done\n# wb-result '));
  assert(again.endsWith('\n* B\n'));
  await assert.rejects(bindBlock(again.replace(': Done',': manual'),b.start,hash),/previous result/);
  await assert.rejects(bindBlock(ai+'\n\n#+RESULTS: ask\n: other',0,hash));
});

test('Target tracks unrelated edits only and refuses an altered input, a new result or duplicate name',async()=>{
  const text='* T\n\n'+py+'\n\n* End',start=text.indexOf('#+name:');
  const a=await bindBlock(text,text.indexOf('print'),hash);
  const delta=[{from:2,to:3,inserted:3},{from:text.length,to:text.length,inserted:6}];
  const moved=moveBlock(start,a.unit.length,delta);
  assert.equal(moved,start+2);
  const next=await matchBlock(text.replace('T','AI!')+' extra',a,moved,hash);
  assert.equal(next.code,'print(2)');assert.equal(next.at,a.at+2);
  assert.equal(moveBlock(start,a.unit.length,[{from:start+1,to:start+2,inserted:1}]),null);
  await assert.rejects(matchBlock(text.replace('2','3'),a,start,hash));
  await assert.rejects(matchBlock(text+'\n'+py,a,start,hash));
  await assert.rejects(matchBlock(apply(text,await resultPlan(text,a,'existing',[],hash)),a,start,hash));
  await assert.rejects(matchBlock(text,a,null,hash));
});

test('Block execution refuses unsupported Babel, commented AI and incomplete or empty inputs',async()=>{
  for(const text of ['#+begin_ai\n\n#+end_ai','#+begin_ai\nabc','#+begin_ai\n* Heading\n#+end_ai',
    '* COMMENT Archive\n'+ai,ai+'\n'+ai,'#+begin_src python :eval never\nprint(1)\n#+end_src',
    '#+begin_src python :dir ..\nprint(1)\n#+end_src','#+PROPERTY: header-args :session other\n'+py]){
    await assert.rejects(bindBlock(text,text.indexOf('#+begin_'),hash));
  }
  assert.equal(blockLocation('#+begin_example\nignored\n#+end_example',0),null);
  assert.equal((await bindBlock('#+begin_ai\nQuestion\n#+end_ai',4,hash)).code,'Question');
});

test('Block and result folds preserve the next section and attached discussion across execution',async()=>{
  const text=ai+'\n\n* Other\n',pair=await inspectNotes({text,name:'Active.org',notes:null},hash);
  const linked=await editNote(pair,{line:3,key:'ee412abb5610e0ab',body:'Related'},hash);
  const b=await bindBlock(linked.text,0,hash);
  const full=apply(linked.text,await resultPlan(linked.text,b,'Two lines\nwith text',[],hash));
  const row=await inspectNotes({...linked,text:full},hash);
  assert.equal(row.rows[0].stale,false);
  const input=blockFold(full,full.indexOf('begin_ai'))!,output=blockFold(full,full.indexOf('RESULTS'))!;
  assert(full.slice(input.from,input.to).endsWith('#+end_ai'));
  assert(full.slice(output.from,output.to).startsWith('\n: Two lines\n: with text'));
  assert(!full.slice(output.from,output.to).includes('wb-p-'));
  assert(apply(full,structurePlan(full,full.indexOf('첫'),full.indexOf('첫'),'python')).indexOf('wb-p-')<full.indexOf('* Other'));
});

test('Insert a peer at point or respect subtree contents, preserving native Org structure',()=>{
  const text='* One\n** Two\nBody\n*** Child\nMore\n* Next\n',end=text.indexOf('\nBody');
  const next=headingPlan(text,end,true);
  const mark=(s:string,p:EditPlan)=>{const a=apply(s,p);return a.slice(0,p.cursor)+'|'+a.slice(p.cursor);};
  assert.equal(mark(text,next),'* One\n** Two\nBody\n*** Child\nMore\n** |\n* Next\n');
  assert.equal(mark(text,headingPlan(text,end)),'* One\n** Two\n** |\nBody\n*** Child\nMore\n* Next\n');
  assert.equal(mark(text,headingPlan(text,end+3)),'* One\n** Two\nBo\n** |dy\n*** Child\nMore\n* Next\n');
  const list='* T\n- [X] One\n- Two\n';
  assert.equal(mark(list,headingPlan(list,list.indexOf('\n- Two'))),'* T\n- [X] One\n- |\n- Two\n');
  const a='* Last\nNo newline';
  assert.equal(mark(a,headingPlan(a,a.length,true)),a+'\n* |\n');
  const b='* Discussion\n'+ai+'\n';
  assert.throws(()=>headingPlan(b,b.indexOf('What')));
  assert.equal(mark(b,headingPlan(b,b.indexOf('What'),true)),b+'* |\n');
  assert.throws(()=>headingPlan('* T\n:PROPERTIES:\n:ID: id\n:END:\n',3));
});
