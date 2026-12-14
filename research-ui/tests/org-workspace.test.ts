import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as api from '../src/index';
import {parseEntry,localTime,day,locate,capture,snippet,stamp,starter,templates,foldPlan,refreshDelay,
  agendaRows,included,calendarDate} from '../src/org-workspace/tools.js';
import {plan,printHTML} from '../src/org-workspace/export.js';

test('Local dates and all five capture types stay Org text',()=>{
  const now=new Date(2026,11,14,9,13);
  assert.match(starter('Field notes',now),/2026-12-14/);
  assert.equal(stamp('2026-12-14','11:30'),'2026-12-14 Mon 11:30');
  assert(!calendarDate('2026-02-29'));
  for(const key of Object.keys(templates)){
    const row=capture({kind:key,title:'Compare estimates',date:'2026-12-14',time:'09:30',
      body:'Keep this literal\n* TODO other\n#+call: inert',tags:'study,plot'},now);
    assert.equal(api.parseOrg(row).headings.length,1);
    assert.match(row,/: \* TODO other\n: #\+call: inert/);
    assert.equal(agendaRows(row).rows.length,1);
    assert.equal(agendaRows(row).rows[0].kind,key==='event'?'Event':key==='deadline'?'Due':'Start');
  }
  assert.throws(()=>stamp('2025-02-29'));
  assert.throws(()=>stamp('2026-12-14','25:03'));
});

test('Dates in source, archive, inactive stamps and comments stay out of an agenda',()=>{
  const {rows,warnings}=agendaRows([
    '#+todo: TODO TEST | COMPLETE',
    '* TODO Start experiment','SCHEDULED: <2026-12-10 Thu> DEADLINE: <2026-12-15 Tue 14:30>',
    '* TEST Read report','[2026-12-14 Mon]','#+begin_src python','* TODO False positive','<2026-12-15 Tue>','#+end_src',
    '* COMPLETE Finished','DEADLINE: <2026-12-13 Sun>','* COMMENT Example','** COMMENT Also private','** TODO Remain hidden',
    '* Archive :ARCHIVE:','** TODO Old task','* Session','<2026-12-16 Wed 14:00-14:30 +1w>',
    '* Previous event','<2026-12-11 Fri>','* Invalid','<2026-02-30 Mon>'
  ].join('\n'));
  assert.deepEqual(rows.map(r=>r.kind),['Start','Event','Due','Event','Task']);
  assert.deepEqual(rows.filter(r=>included(r,'day','2026-12-14')).map(r=>r.kind),['Start']);
  assert.deepEqual(rows.filter(r=>included(r,'week','2026-12-14')).map(r=>r.kind),['Start','Due','Event']);
  assert.equal(rows.at(-1)?.state,'TEST');assert.equal(rows[3].repeat,'+1w');
  assert(warnings.some(x=>x.includes('date')) && warnings.some(x=>x.includes('Repeating')));
});

test('A unique local target is required',()=>{
  const org=api.parseOrg('* A\n:PROPERTIES:\n:ID: exact\n:END:\n* B\n* B\n#+name: eq-sample\n\\[\nx\n\\]');
  assert.equal(locate(org,'id:exact'),1);assert.equal(locate(org,'eq-sample'),7);
  assert.throws(()=>locate(org,'*B'));assert.throws(()=>locate(org,'#unknown'));
});

test('Source and equation snippets keep one boundary and a fresh name',()=>{
  const values={path:'',title:'Distance',body:'x = 2'};
  assert.match(snippet('equation',values,'#+name: eq-distance','A.org'),/eq-distance-2/);
  assert.match(snippet('python',values,'','A.org'),/:eval never/);
  assert.throws(()=>snippet('python',{...values,body:'pass\n#+end_src\n* New'},'','A.org'));
  assert.throws(()=>snippet('equation',{...values,body:'x \\]'},'','A.org'));
});

test('Static copy keeps named links, ignores private trees and never expands active directives',()=>{
  const model=plan(['#+title: Trial','#+author: Omitted','#+include: "Other.org"','* Theory',
    ':PROPERTIES:',':CUSTOM_ID: result',':END:','Read [[#result][here]]. See [[eq-name][the formula]].',
    '#+name: eq-name','\\[','y=mx','\\]','#+begin_src python :exports none','print(4567)','#+end_src',
    '[[file:path/to/image.png]]','Following paragraph.','* Excluded :noexport:','** COMMENT Private','** Details','hidden phrase',
    '* End','#+begin_export html','<script>run()</script>','#+end_export','[[file:private.org]]'].join('\n'),'doc.org',(_,path)=>path);
  assert.deepEqual(model.files,['path/to/image.png']);
  const {html}=printHTML(model,{title:'A <title>',tasks:false,author:false,code:true,numbered:true,images:new Map()});
  assert(!/private\.org|Other\.org|hidden phrase|Omitted|4567|image\.png|<script|run\(\)/.test(html));
  assert(html.includes('A &lt;title&gt;')&&html.includes('id="eq-name"')&&html.includes('href="#result"'));
  assert(html.includes('Following paragraph.')&&html.includes('Image omitted')&&html.includes('<svg'));
});

test('Local draft time stays in the user calendar even at a day boundary',()=>{
  const now=new Date(2026,11,14,0,3);
  assert.equal(day(now),'2026-12-14');assert.equal(localTime(now),'00:03');
  const body={kind:'note',title:'Keep this',body:'A note',date:'',time:'',tags:''};
  const text=capture(body,now);
  assert.match(text,/:CREATED: \[2026-12-14 Mon 00:03\]/);
  assert.equal(agendaRows(text).rows.length,0);
  assert.equal(agendaRows(capture({...body,kind:'task',date:day(now),time:localTime(now)},now)).rows[0].time,'00:03');
});
test('Paste restores a single generated record and protects the entry boundary',()=>{
  const created=new Date(2026,11,14,9,13);
  for(const kind of Object.keys(templates)){
    const row={kind,title:'Compare estimates · 측정 A',date:'2026-12-20',time:'15:21',
      body:'Keep this literal\n* TODO other\n#+call: inert\n',tags:'study,plot 연구'};
    const text=capture(row,created);
    const parsed=parseEntry(text.replaceAll('\n','\r\n'));
    assert.equal(parsed.raw,text);assert.equal(parsed.entry.kind,kind);
    assert.equal(parsed.entry.title,row.title);assert.equal(parsed.entry.body,row.body);
    assert.equal(parsed.entry.tags,'study plot 연구');assert.equal(parsed.entry.time,row.time);
    assert.equal(parsed.entry.created.getTime(),created.getTime());
    for(const bad of [text+text,text+'* Another\n',text+'#+call: example\n',text.replace('Sun','Mon'),text.replace('09:13','25:42'),'',null])
      assert.throws(()=>parseEntry(bad));
  }
  for(const kind of ['note','task','reading']) {
    const row={kind,title:'An earlier item',date:'',time:'',body:'',tags:''};
    const text=capture(row,created);
    assert.equal(parseEntry(text.slice(0,-1)).raw,text);
    assert(!parseEntry(text).entry.scheduled);
  }
});
