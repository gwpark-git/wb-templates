import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {parseOrg,foldPlan,refreshDelay,snippet,locate,parseEntry} from '@wb/research-ui/org-tools';
import {plan,printHTML} from '@wb/research-ui/org-export';
import {showOrganizer} from '@wb/research-ui/org-dialogs';

test('The independent editor cycles headings and maps Unicode offsets exactly',()=>{
  const text='* One 🪐\nFirst.\n** Two\nSecond.\n* Three\nThird.\n';
  const all=foldPlan(text,1,true,[]);
  assert.deepEqual(all.next.map(({from,to})=>text.slice(from,to)),['\nFirst.\n** Two\nSecond.','\nThird.']);
  const bodies=foldPlan(text,1,true,all.next);
  assert.deepEqual(bodies.next.map(({from,to})=>text.slice(from,to)),['\nFirst.','\nSecond.','\nThird.']);
  assert.deepEqual(foldPlan(text,1,true,bodies.next).next,[]);
  assert.deepEqual(foldPlan(text,1,false,all.next).before,[all.next[0]]);
  assert.throws(()=>foldPlan(text,2,false,[]));
  assert.throws(()=>foldPlan('a\r\nb',1,true,[]));
  assert.equal(refreshDelay(text),350);
  assert.equal(refreshDelay('a'.repeat(8001)),1000);
  assert.equal(refreshDelay('a'.repeat(80001)),-1);
  assert.equal(refreshDelay('$x$'.repeat(121)),-1);
  assert.equal(typeof showOrganizer,'function');
});

test('Text and resolver boundaries keep unselected and unapproved assets outside the reading copy',()=>{
  const sample='#+title: Trial\n* Section\n[[file:one.png]]\n* Hidden :noexport:\n[[file:two.png]]';
  assert.throws(()=>snippet('figure',{path:'one.png',title:'Fig',body:''},'','Study.org'));
  assert.deepEqual(plan(sample,'Study.org').files,[]);
  const calls:string[]=[];
  const book=plan(sample,'Study.org',(_,path)=>{calls.push(path);return path;});
  assert.deepEqual(calls,['one.png']);
  assert.throws(()=>printHTML({...book},{title:'Title'}));
  const images=new Map([['one.png','data:image/png;base64,invalid" extra="text']]);
  assert.throws(()=>printHTML(book,{title:'Title',images}));
  images.clear();images.set('two.png','data:image/png;base64,iVBORw0KGgoABC==');
  assert.throws(()=>printHTML(book,{title:'Title',images}));
  const output=printHTML(book,{title:'Plain <text>'});
  assert(!output.html.includes('two.png')&&!output.html.includes('<img'));
  assert(output.html.includes('Plain &lt;text&gt;'));
  const org=parseOrg('* Test\n#+name: token\nText\n#+name: token\nText');
  assert.throws(()=>locate(org,'token'));
});

test('An earlier copied entry stays readable without importing any destination',()=>{
  const value='* TODO Check units  :plot:\nSCHEDULED: <2026-12-16 Wed 10:30>\n:PROPERTIES:\n:CREATED: [2026-12-14 Mon 09:00]\n:END:\n: Keep a single result.\n';
  const old=parseEntry(value);
  assert.equal(old.raw,value);
  assert(!('path' in old.entry));
  assert.throws(()=>parseEntry(value+'* Another\n'));
});

test('Optional views delegate storage, remote calls and editor writes',()=>{
  const dir=new URL('../src/org-workspace/',import.meta.url);
  for(const name of readdirSync(dir).filter(n=>/\.(?:js|tsx|ts)$/.test(n))){
    const text=readFileSync(new URL(name,dir),'utf8');
    assert.doesNotMatch(text,/navigator\.clipboard|localStorage|sessionStorage|BroadcastChannel|@jupyterlab|@codemirror|XMLHttpRequest|\bfetch\s*\(|window\.open|dangerouslySetInnerHTML|\.innerHTML\s*=/,name);
  }
});
