import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {parseOrg,locate} from '../src/org-workspace/tools.js';
import {viewerExcerpt,treeAt,templatePlan,nestAnswer,answerPlan,pythonAt,resultPlan,inspectNotes,editNote,notesLeaf,type EditPlan} from '../src/org-workspace/research.js';

const hash=async (v:string)=>createHash('sha256').update(v).digest('hex');
const apply=(text:string,p:EditPlan)=>text.slice(0,p.from)+p.insert+text.slice(p.to);
const operation='fcdd6ad9-afdd-4fdb-9f4d-350920bc5228';
const text='#+title: Example\n\n* Start 📌\nA short explanation.\n** Children\nBody\n* End\nLast\n';
const offset=text.indexOf('short'),name='My notes.org';
const request={text,offset,name,operation,question:'What is x?',answer:'# First\nHere.\n### Units\nSI.\n# Second\nYes.'};

test('Tree positions use LF and UTF-16, separate body from subtree and preserve siblings',()=>{
  const t=treeAt(text,offset);
  assert.equal(t.body,'A short explanation.\n');assert.ok(t.subtree.endsWith('Body\n'));
  assert.equal(treeAt(text,text.indexOf('* End')).heading?.title,'End');
  assert.equal(treeAt(text,text.length).heading?.title,'End');
  assert.equal(treeAt('',0).level,0);
  assert.throws(()=>treeAt('wrong\rline',0));
  for(const [kind,level] of [['child',2],['peer',1]] as const){
    const p=templatePlan(text,offset,{kind,title:'New'});
    assert.equal(p.from,text.indexOf('* End'));
    assert.equal(parseOrg(apply(text,p)).headings[2].level,level);
  }
  const p=templatePlan(text,offset,{kind:'metadata',title:'Ignore',author:'User A'});
  assert.ok(p.insert.includes('#+author: User A'));assert.ok(!p.insert.includes('#+title:'));
  assert.throws(()=>templatePlan(apply(text,p),0,{kind:'metadata',author:'B'}));
  assert.throws(()=>templatePlan(text,offset,{kind:'todo',title:'x\n* Fake'}));
});
test('Answer is a child of the reviewed request, with no sibling capture or run permission',()=>{
  const p=answerPlan(request);
  assert.deepEqual(parseOrg(apply(text,p)).headings.map(h=>h.level),[1,2,2,3,4,5,4,1]);
  assert.throws(()=>answerPlan({...request,text:apply(text,p)}));
  const rendered=nestAnswer('** TODO Item :tag:\n#+include: "/hidden"\n:PROPERTIES:\n[[file:x]]\n~~~python\nprint("a")\n#+end_src\n* trap\n~~~\n#+begin_src sh :eval yes\nls\n#+end_src',2);
  assert.deepEqual(parseOrg(rendered).headings.map(h=>[h.level,h.todo,h.tags]),[[3,undefined,[]]]);
  assert.ok(!rendered.includes('[[file:'));assert.doesNotMatch(rendered,/^#\+include:/mi);
  assert.equal(rendered.match(/:eval never/g)?.length,2);
  assert.throws(()=>pythonAt(rendered,rendered.indexOf('print')));
  assert.equal(nestAnswer('$$\nx=1\n$$',2),'$$\nx=1\n$$');
});
test('Long or linked answers return to a stable per-operation target',()=>{
  const p=answerPlan({...request,answer:'test '.repeat(1300)});
  assert.equal(p.document?.name,'My notes.answer-'+operation+'.org');
  assert.ok(p.document!.text.includes('[[file:My notes.org::#wb-q-'+operation+']'));
  assert.ok(locate(parseOrg(apply(text,p)),'#wb-q-'+operation)>0);
  assert.ok(locate(parseOrg(p.document!.text),'#wb-a-'+operation)>0);
  assert.throws(()=>answerPlan({...request,name:'../notes.org',placement:'file'}));
  assert.ok(!answerPlan({...request,placement:'child'}).document);
});
test('Named Python blocks refuse assumed headers and protect previous results',async()=>{
  const p=templatePlan(text,offset,{kind:'plot'}),full=apply(text,p);
  const b=pythonAt(full,p.cursor);
  assert.equal(b.name,'figure');assert.match(b.code,/plt\.show\(\)/);
  assert.equal(pythonAt(full,full.indexOf('#+name:')).code,b.code);
  for(const args of [':eval never',':eval no',':file x.png',':dir /',':session others',':noweb yes',':eval yes :eval yes'])
    assert.throws(()=>pythonAt(full.replace(':eval never-export',args),full.indexOf('#+begin_src')));
  assert.throws(()=>pythonAt(full+'#+property: header-args :eval never',p.cursor));
  const fig='wb-fig-'+operation+'-1.png';
  const once=apply(full,await resultPlan(full,b,'Test\n* Unsafe',[fig],hash));
  assert.match(once,/: \* Unsafe/);assert.match(once,/\[\[file:wb-fig-/);
  const twice=apply(once,await resultPlan(once,b,'New',[],hash));
  assert.equal(twice.match(/#\+RESULTS:/g)?.length,1);assert.ok(!twice.includes('Unsafe'));assert.ok(twice.includes('* End'));
  await assert.rejects(resultPlan(once.replace('Test','Edited'),b,'Another',[],hash));
  await assert.rejects(resultPlan(once,b,'Another',['bad.png'],hash));
});
test('A portable pair has one stable passage ID, literal replies and independently checked backlinks',async()=>{
  const base=await inspectNotes({name,text,notes:null},hash),key='c006c840663957d3';
  const a=await editNote(base,{line:4,key,body:'One\n* No agenda'},hash);
  assert.ok(a.text.includes('explanation. <<wb-p-'+key+'>> [[file:My notes.notes.org::#wb-c-'+key+'][C1]]'));
  assert.ok(a.notes!.includes('[[file:My notes.org::wb-p-'+key+'][Back to text]]'));
  assert.equal(locate(parseOrg(a.text),'wb-p-'+key),4);
  const b=await editNote(a,{line:4,key,body:'Two'},hash);
  assert.equal(b.text,a.text);assert.equal(b.rows[0].bodies.length,2);
  const c=await editNote(b,{toggle:true,key},hash);assert.equal(c.rows[0].state,'DONE');
  const stale=await inspectNotes({...a,text:a.text.replace('short','new')},hash);
  assert.equal(stale.rows[0].passage,undefined);
  assert.ok(stale.rows[0].stale);await assert.rejects(editNote(stale,{key,toggle:true},hash));
  await assert.rejects(inspectNotes({...a,notes:a.notes!.replace('Back to text','Edit')},hash));
  await assert.rejects(inspectNotes({...a,text:a.text+a.text},hash));
  assert.throws(()=>notesLeaf('../other.org'));
});
test('Math and code comments land on standalone lines after the intact source',async()=>{
  for(const raw of ['\\[\nx=1\n\\]','#+begin_src python\nprint(2)\n#+end_src','| x | y |\n| 2 | 4 |']){
    const pair=await inspectNotes({name,text:'* Title\n'+raw+'\n',notes:null},hash);
    const edited=await editNote(pair,{line:2,key:'7fa5ce789eadb58f',body:'Read me'},hash);
    assert.ok(edited.text.includes(raw+'\n\n<<wb-p-'));assert.equal(edited.rows[0].start,2);
    assert.equal(edited.rows[0].stale,false);
    assert.equal(edited.rows[0].passage,raw);
  }
});

test('No accidental heading, task, property or file activation in a mixed response',()=>{
  const text=nestAnswer('## COMMENT ignore\n#+call: risky()\n:PROPERTIES:\n:eval: yes\n:END:\n* DONE item :private:\n[[file:bad.png]]\n#+begin_src python :eval yes\n#+include: bad\n#+end_src',4);
  const doc=parseOrg(text);
  assert.equal(doc.headings.length,2);
  assert.ok(doc.headings.every(h=>!h.todo&&!h.tags.length&&h.level>4));
  assert.equal(doc.headings.flatMap(h=>h.blocks).filter(b=>b.kind==='keyword'||b.kind==='drawer').length,0);
  assert.doesNotMatch(text,/^#\+call:|^#\+include:|\[\[file:/mi);
  assert.throws(()=>pythonAt(text,text.indexOf('#+begin_src')));
});
test('A matching hash alone does not permit replacing arbitrary text',async()=>{
  const plain='#+begin_src python\nprint(2)\n#+end_src',malformed='#+RESULTS:\n* Preserve my work';
  const full=plain+'\n\n'+malformed+'\n# wb-result '+await hash(malformed);
  await assert.rejects(resultPlan(full,pythonAt(full,0),'next',[],hash));
});
test('Comment and code safety preserve earlier pairs and do not consume changed or missing notes',async()=>{
  const pair=await inspectNotes({name,text,notes:null},hash);
  const first=await editNote(pair,{line:4,key:'8b1a3cd58e49acde',body:'See earlier'},hash);
  const moved=await inspectNotes({...first,text:'Another section.\n\n'+first.text},hash);
  assert.equal(moved.rows[0].start,6);assert.equal(moved.rows[0].stale,false);
  await assert.rejects(inspectNotes({...first,notes:null},hash));
  await assert.rejects(inspectNotes({...first,notes:first.notes!.replace('My notes.org','other.org')},hash));
  await assert.rejects(editNote(pair,{line:1,key:'8b1a3cd58e49acde',body:'A title'},hash));
  assert.throws(()=>templatePlan(text,offset,{kind:'source',language:'sh :eval yes'}));
  assert.throws(()=>templatePlan(text,offset,{kind:'python',body:'#+end_src\n* New'}));
});

test('The discussion stays on the code across a result, a figure, a rerun and a subsequent template',async()=>{
  const text='* Here\n#+name: calc\n#+begin_src python\nprint(12)\n#+end_src\n\n* Next\n';
  const base=await inspectNotes({name,text,notes:null},hash);
  const a=await editNote(base,{line:4,key:'8b1a3cd58e49acde',body:'Why 12?'},hash);
  const run=async (doc:string,output:string,images:string[])=>apply(doc,await resultPlan(doc,pythonAt(doc,doc.indexOf('print')),output,images,hash));
  const figure='wb-fig-'+operation+'-1.png';
  const once=await run(a.text,'12',[figure]);
  const twice=await run(once,'24',[]);
  for(const s of [a.text,once,twice]){
    const verified=await inspectNotes({...a,text:s},hash);
    assert.equal(verified.rows[0].start,3);assert.equal(verified.rows[0].stale,false);
    const replied=await editNote(verified,{line:4,key:'8b1a3cd58e49acde',body:'Check units'},hash);
    assert.equal(replied.rows[0].bodies.length,2);
    for(const word of ['print','#+RESULTS:',': 12','wb-fig-', 'wb-result','<<wb-p-']){
      if(!s.includes(word))continue;
      const after=apply(s,templatePlan(s,s.indexOf(word),{kind:'table'}));
      assert.ok(after.indexOf('<<wb-p-')<after.indexOf('#+name: data'));
      assert.equal((await inspectNotes({...a,text:after},hash)).rows[0].stale,false);
    }
  }
  assert.equal((await inspectNotes({...a,text:once.replace(': 12',': 17')},hash)).rows[0].stale,true);
  assert.equal((await inspectNotes({...a,text:twice.replace('print(12)','print(24)')},hash)).rows[0].stale,true);
});

test('A later comment can cross only a verified adjacent result of its own block',async()=>{
  const plain='* Calculation\n#+begin_src python\nprint(2)\n#+end_src\n';
  const text=apply(plain,await resultPlan(plain,pythonAt(plain,plain.indexOf('print')),'2',[],hash));
  const input={name,text,notes:null},edit={line:3,key:'8b1a3cd58e49acde',body:'Read me'};
  const a=await editNote(await inspectNotes(input,hash),edit,hash);
  assert.equal(a.rows[0].start,2);assert.equal(a.rows[0].stale,false);
  assert.ok(a.text.indexOf('<<wb-p-')>a.text.indexOf('# wb-result'));
  for(const edited of [text.replace(': 2',': 99'),text.replace('#+RESULTS:','#+RESULTS: other'),text.replace('# wb-result','# plain')])
    await assert.rejects(editNote(await inspectNotes({...input,text:edited},hash),edit,hash));
});

test('Viewer questions omit native discussion markers and keep every other source character',async()=>{
  const base='* Intro\nBefore\nα📎 A finding\nLast\n';
  const checked=await inspectNotes({name,text:base,notes:null},hash);
  const a=await editNote(checked,{key:'a7a5ce789eadb58f',line:3,body:'My note'},hash);
  assert.equal(a.rows[0].passage,'α📎 A finding');
  assert.equal(viewerExcerpt(a.text,0,a.text.length),base);
  assert.equal(viewerExcerpt(a.text,a.text.indexOf('A finding'),a.text.indexOf('Last')),'A finding\n');
  assert.equal(viewerExcerpt(a.text,a.text.indexOf('α'),a.text.indexOf(' A finding')),'α📎');
  assert.equal(viewerExcerpt(a.text,0,a.text.indexOf('<<wb-p-')+8),base.slice(0,base.indexOf('\nLast')));
  assert.equal(viewerExcerpt('[[file:ordinary.org]]',0,21),'[[file:ordinary.org]]');
  for(const [a,b] of [[-1,2],[0,200],[3,2],[1,1],[0.2,1]])assert.throws(()=>viewerExcerpt(base,a,b));
});
