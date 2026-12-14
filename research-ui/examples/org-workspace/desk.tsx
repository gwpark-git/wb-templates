/** An in-memory editor demonstrates the workspace with no Notebook, service or filesystem grant. */
import React from 'react';
import {createRoot} from 'react-dom/client';
import {OrgReader,type OrgReaderHost,type ReaderCommand,type Snapshot} from '@wb/research-ui/org-reader';
import {locate,parseOrg,refreshDelay} from '@wb/research-ui/org-tools';
import {pasteEntry,showOrganizer,type OrganizerHost,type Registration} from '@wb/research-ui/org-dialogs';
import {showExport} from '@wb/research-ui/org-print';
import '@wb/research-ui/styles.css';
import '@wb/research-ui/org-reader.css';
import './desk.css';

const main=document.querySelector('main')!;
const area=document.querySelector<HTMLTextAreaElement>('#notes')!;
const status=(text:string)=>{document.querySelector('#status')!.textContent=text;};
const name='Calibration.org';
area.value=String.raw`#+title: Reading a scale

* From pixels to distance
:PROPERTIES:
:CUSTOM_ID: scale
:END:
An image records a shift in pixels. With a scale of 0.4 micrometres per pixel, a 5 pixel shift gives 2.0 micrometres.

#+name: eq-scale
\[
  \boxed{d = s \, \Delta p}
\]

* Check three readings
Compare [[eq-scale][the equation]] with the table. These values are synthetic.

| Image | Shift (px) | Distance (µm) |
|-------+------------+---------------|
| A     |          5 |           2.0 |
| B     |          8 |           3.2 |
| C     |         10 |           4.0 |

** TODO Verify the scale
Return to [[#scale][the original assumption]] before using another image.
`;
const initialText=area.value;
async function snapshot():Promise<Snapshot> {
  const text=area.value;
  const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text));
  const version=Array.from(new Uint8Array(bytes),n=>n.toString(16).padStart(2,'0')).join('');
  return {id:'calibration',name,version,text};
}
function write(file:string,text:string,type:string) {
  const a=document.createElement('a');
  const url=URL.createObjectURL(new Blob([text],{type}));
  a.href=url;a.download=file;a.click();setTimeout(()=>URL.revokeObjectURL(url),20000);
  status('Download requested. Check '+file+' before closing the tab.');
}
let send:((command:ReaderCommand)=>void)|undefined;
const signal=()=>area.dispatchEvent(new Event('input'));
function layout(kind:string){
  main.dataset.layout=kind;signal();
}
function go(s:Snapshot,line:number) {
  if(s.text!==area.value)throw Error('Refresh the reading pane before following this reference.');
  const lines=area.value.split('\n');
  if(line<1||line>lines.length)throw Error('Choose a visible line.');
  const start=lines.slice(0,line-1).reduce((n,line)=>n+line.length+1,0);
  area.setSelectionRange(start,start+lines[line-1].length);
  area.scrollTop=Math.max(0,(line-3)*parseFloat(getComputedStyle(area).lineHeight));
  status('The selected passage starts on line '+line+'.');
}
const editor:OrgReaderHost={
  snapshot, go, layout,
  connect(handler){send=handler;return ()=>{send=undefined;};},
  same:s=>s.text===area.value&&s.name===name,
  dirty:()=>area.value!==initialText,
  visible:()=>!document.hidden&&main.dataset.layout!=='edit',
  hide:()=>layout('edit'), automatic(){},delay:()=>refreshDelay(area.value),
  listen(fn){
    area.addEventListener('input',fn);document.addEventListener('visibilitychange',fn);
    return ()=>{area.removeEventListener('input',fn);document.removeEventListener('visibilitychange',fn);};
  },
  follow(s,target){
    try{send?.({jump:locate(parseOrg(s.text),target),version:s.version});}
    catch{status('Only unique references within this example open here.');}
  },
  copy:text=>navigator.clipboard.writeText(text),
  downloadNotes:json=>write('passage-notes.json',json,'application/json'),
  readNotes:file=>file.text()
};

// This host has exactly one local document. Registration is transient and
// the last action confirms the exact addition against the original snapshot.
function only(path:string){
  if(path!==name)throw Error('This example has one in-memory document, '+name+'.');
  return path;
}
const local='This tab';
const data:Registration[]=[{profile:local,group:'Lab',path:name}];
const organizer:OrganizerHost={
  path:name, local,orgPath:only, get:async path=>only(path),
  async registry(){
    return {names:[local],data,available:r=>r.profile===local&&r.path===name,
      async save(rows){data.splice(0,data.length,...rows);}};
  },
  async create(){throw Error('New files require a host editor. Use '+name+'.');},
  async readOrg(path){return {...await snapshot(),path:only(path),dirty:editor.dirty()};},
  async visit(payload,dialog,valid=()=>true){
    only(payload.path);
    const s=await snapshot();
    if(!valid()||!editor.same(s)||payload.version!==s.version)throw Error('Check the current source first.');
    if(payload.addition){
      if(!window.confirm('Append to this tab only?\n\n'+payload.addition))return;
      area.value+='\n'+payload.addition;signal();
      status('Added to this tab. Choose Download Org to keep your edited document.');
    }else if(payload.line){
      send?.({layout:'side'});send?.({jump:payload.line,version:s.version});
    }
    dialog.close();
  },
  copy:text=>navigator.clipboard.writeText(text),
  paste:apply=>pasteEntry(apply,{read:()=>navigator.clipboard.readText()}),
  labels:{account:'this example',other:'The example has one document.'}
};
async function start(){
  const initial=await snapshot();
  createRoot(document.querySelector('#reader')!).render(<OrgReader host={editor} initial={initial}/>);
  const click=(id:string,action:()=>void)=>{document.getElementById(id)!.onclick=action;};
  click('open',()=>send?.({layout:'side'}));
  click('capture',()=>void showOrganizer('capture',organizer));
  click('source',()=>write(name,area.value,'text/plain;charset=utf-8'));
  click('export',()=>{
    const text=area.value;
    void showExport({
      name,path:name,text,dirty:editor.dirty(),same:()=>text===area.value,
      async image(){throw Error('This example does not read other files.');},
      print(frame){frame.contentWindow?.focus();frame.contentWindow?.print();},
      download:(filename,html)=>write(filename,html,'text/html;charset=utf-8')
    }).catch(()=>status('Check the document length, title and syntax.'));
  });
  status('Use Agenda to locate the open task. Download Org to keep your changes.');
}
start().catch(()=>status('Use a modern browser with Web Crypto in a secure context.'));
