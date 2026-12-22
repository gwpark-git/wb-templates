import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {parseOrg,codeRanges,figureLink,managedFigure} from '../src/org-workspace/tools.js';
import {bindBlock,matchBlock,resultPlan} from '../src/org-workspace/research.js';
import {resultLines} from '../src/org';

const hash=async (s:string)=>createHash('sha256').update(s).digest('hex');
const py='#+name: fit\n#+begin_src python\nprint(2)\n#+end_src';
const leaf='wb-fig-01234567-89ab-cdef-0123-456789abcdef-1.png';
const figure='figures/'+leaf;
const link=(v:string)=>'[[file:'+v+']]';
test('Code folds keep source headers, prose, nested headings, prompts and results',()=>{
  const text='#+title: One\n'+py+'\n\n#+RESULTS: fit\n: 2\n* Force 🌿\n** Methods\nCaption stays\n'+
    '#+CAPTION: A measured series\n  #+BEGIN_SRC R :results output\nx <- 1\nprint(x)\n  #+END_SRC\n'+
    '#+begin_ai\nA question\n#+end_ai\n#+begin_example\n#+begin_src python\nliteral\n#+end_src\n#+end_example';
  const ranges=codeRanges(parseOrg(text));
  assert.deepEqual(ranges.map(i=>i.label),['fit · python · 1 line','A measured series · R · 2 lines']);
  assert.deepEqual(ranges.map(i=>text.slice(i.from,i.to)),['\nprint(2)\n#+end_src','\nx <- 1\nprint(x)\n  #+END_SRC']);
  const win=text.replaceAll('\n','\r\n');
  assert.equal(win.slice(codeRanges(parseOrg(win))[0].from,codeRanges(parseOrg(win))[0].to),'\r\nprint(2)\r\n#+end_src');
});
test('Do not silently conceal unclosed, ambiguous, blank or literal blocks',()=>{
  for(const body of ['','\t   ','x\n* Next heading\ntext','#+begin_src sh\nx'])
    assert.deepEqual(codeRanges(parseOrg('#+begin_src python\n'+body+'\n#+end_src')),[]);
  for(const s of ['#+begin_src python\nx=1','#+begin_src python\nx\n#+end_example','#+begin_quote\nx\n#+end_quote'])
    assert.deepEqual(codeRanges(parseOrg(s)),[]);
});
test('Only literal relative managed figures can become result links',async()=>{
  for(const ok of [leaf,figure]){assert.equal(figureLink(link(ok)),ok);assert(managedFigure(ok));}
  const b=await bindBlock(py,py.indexOf('print'),hash);
  for(const bad of ['../'+leaf,'./'+leaf,'figures//'+leaf,'/figures/'+leaf,'figures/../'+leaf,'figures%2f'+leaf,
    'data:'+leaf,'https://host/'+figure,'a/'+leaf,'figures\\'+leaf,figure+'#here',figure+'?a',figure+'\n',
    figure.replace('01234567-89ab-cdef-0123-456789abcdef','0'.repeat(36)),figure.replace('-1.png','-9.png'),figure.replace('.png','.svg'),figure+'[private]']){
    assert.equal(managedFigure(bad),false,bad);
    assert.equal(figureLink(link(bad)),null);
    await assert.rejects(resultPlan(py,b,'',[bad],hash),/figure names/);
  }
  assert.equal(figureLink(link(figure)+' plus other content'),null);
});
test('Replacement validates old checksums, mixed text with PNG and image-only results for both path generations',async()=>{
  const b=await bindBlock(py,py.indexOf('print'),hash);
  for(const f of [leaf,figure])for(const out of ['','Mean 2']){
    const saved=py+(await resultPlan(py,b,out,[f],hash)).insert;
    const prev=await bindBlock(saved,b.start,hash);
    await matchBlock(saved,prev,b.begin,hash);
    if(out){
      const doc=parseOrg(saved),p=doc.preamble.find(x=>x.kind==='paragraph')!;
      assert.deepEqual(resultLines(doc,p)?.pictures,[link(f)]);
    }
    const next=await resultPlan(saved,prev,'Mean 3',[figure],hash);
    assert.equal(next.to,saved.length);
    assert(next.insert.includes(link(figure)));
    await assert.rejects(bindBlock(saved.replace(f,'../'+leaf),b.start,hash),/previous result/);
    await assert.rejects(resultPlan(saved.replace(f,'../'+leaf),prev,'',[figure],hash),/Existing results/);
  }
});
