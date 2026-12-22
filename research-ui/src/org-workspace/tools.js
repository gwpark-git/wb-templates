// Small entry for text editing. No React, rendering, service or file dependencies.
import {parseOrg} from '../org';
import {localDay as day} from './agenda';
export {parseOrg};
export {managedFigure,figureLink,codeSummary,codeRanges} from '../org';
export {orgPictures,answerPictures,pictureParts,hasPictureSyntax} from './pictures';
export {agendaRows, calendarDate, compare, entryTime, included} from './agenda';

/** Return -1 for a manual refresh. The host can pause earlier for a hidden or composing editor. */
export function refreshDelay(buf){
  if(buf.length>80000||buf.split('\n',2002).length>2000||(buf.match(/\$|\\\(|\\\[|\\begin\{/g)||[]).length>240)return -1;
  return buf.length>8000?1000:350;
}


/** Calculate the next outline cycle on LF text. Offsets are UTF-16, as in browser editors. */
export function foldPlan(text,row,whole,folds){
  if(text.length>600000||text.includes('\r')||text.split('\n',14001).length>14000)
    throw Error('Use bounded LF text for outline folding.');
  const org=parseOrg(text);
  let startAt=0;
  const lines=org.lines.map(line=>{
    const from=startAt,to=from+line.length;startAt=to+1;return {from,to};
  });
  const current=org.headings.find(h=>h.lineStart===row);
  if(!whole&&!current)throw Error('Put the cursor on an Org heading.');
  if(!org.headings.length)throw Error('No Org headings in this file.');
  const start=whole?0:lines[row-1].from, end=whole?text.length:lines[current.lineEnd-1].to;
  const before=folds.filter(r=>whole||(r.from>=start&&r.to<=end));
  const targets=(entries,bodyOnly=false)=>entries.flatMap(h=>{
    const from=lines[h.lineStart-1].to;
    const last=bodyOnly&&h.children.length?h.children[0].lineStart-1:h.lineEnd;
    const to=lines[last-1].to;
    return to>from?[{from,to}]:[];
  });
  const overview=targets(whole?org.sections:[current]);
  const content=whole?targets(org.headings,true):[...targets([current],true),...targets(current.children)];
  const same=(a,b)=>a.length===b.length && a.every((r,i)=>r.from===b[i].from&&r.to===b[i].to);
  if(!overview.length&&!before.length)throw Error('There is no body under this heading.');
  let next=overview;
  if(same(before,overview)) next=same(overview,content)?[]:content;
  else if(same(before,content))next=[];
  return {before,next,label:!next.length?'Full text':next===overview?'Outline folded':'Headings visible'};
}

/** Resolve one heading, property, keyword, line or inline marker. Ambiguity is a refusal. */
export function locate(org,term){
  if(!term)return org.headings[0]?.lineStart||1;
  let key;
  try{key=decodeURIComponent(term);}catch{throw Error('Invalid heading link.');}
  let lines=[];
  if(/^(?:L)?[1-9]\d*$/.test(key)&&Number(key.replace(/^L/,''))<=org.lines.length)
    return Number(key.replace(/^L/,''));
  if(/^(?:#|id:)/i.test(key)){
    const id=key.replace(/^(?:#|id:)/i,'');
    for(const h of org.headings){
      const drawer=h.blocks.find(b=>b.kind==='drawer'&&b.drawerName.toUpperCase()==='PROPERTIES');
      if(h.explicitId===id || drawer?.raw.split('\n').some(s=>s.match(/^\s*:(?:ID|CUSTOM_ID):\s*(.*?)\s*$/i)?.[1]===id))lines.push(h.lineStart);
    }
  }else{
    const id=key.replace(/^\*+\s*/,'').trim();
    lines=org.headings.filter(h=>h.title===id).map(h=>h.lineStart);
    if(!lines.length){
      for(const b of [org.preamble,...org.headings.map(h=>h.blocks)].flat()){
        if(b.kind==='keyword'&&b.raw.match(/^\s*#\+name:\s*(.+?)\s*$/i)?.[1]===id)lines.push(b.lineStart);
        if(['paragraph','list'].includes(b.kind)&&b.raw.includes('<<'+id+'>>'))lines.push(b.lineStart);
      }
    }
  }
  if(lines.length!==1)throw Error(lines.length?'Several headings match. Use a unique CUSTOM_ID.':'No matching heading, ID or target in this document.');
  return lines[0];
}
export function stamp(date,time=''){
  if(!/^\d{4}-\d\d-\d\d$/.test(date)||!Number.isFinite(Date.parse(date))||new Date(date).toISOString().slice(0,10)!==date||
    (time&&!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)))throw Error('Choose a valid date and time.');
  const weekday=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'][new Date(date+'T12:00Z').getUTCDay()];
  return date+' '+weekday+(time?' '+time:'');
}
export {day};
export function localTime(now=new Date()){
  return String(now.getHours()).padStart(2,'0')+':'+String(now.getMinutes()).padStart(2,'0');
}
export function starter(title,now=new Date()){
  const clean=title.replace(/[\x00-\x1f]/g,' ').slice(0,140).trim()||'Research notes';
  return '#+title: '+clean+'\n#+date: '+day(now)+'\n#+language: en\n#+options: toc:2 ^:nil\n#+startup: showall\n#+todo: TODO NEXT WAIT | DONE CANCELLED\n\n* Notes\n\n* Tasks\n\n* References\n';
}
export const templates=Object.freeze({task:'Task',deadline:'Deadline',event:'Meeting',note:'Note',reading:'Reading note'});
/** Emit a single inert heading. Body lines are literal Org fixed-width text. */
export function capture({kind,title,body,date,time,tags},now=new Date()){
  title=title.trim();
  if(!Object.hasOwn(templates,kind)||!title||title.length>200||/[\r\n\x00]/.test(title)||/^(?:COMMENT|DONE|CANCELLED|TODO|NEXT|WAIT)\b/.test(title))
    throw Error('Enter a single title without an initial Org status.');
  if(body.length>8000||body.includes('\0'))throw Error('Keep the note within 8,000 characters.');
  const labels=tags.trim().split(/[ ,:]+/).filter(Boolean);
  if(labels.some(tag=>!/^[\p{L}\p{N}_@-]{1,32}$/u.test(tag))||labels.length>10)
    throw Error('Enter short tags separated by spaces.');
  const task=kind==='task'||kind==='deadline', meeting=kind==='event';
  let s='* '+(task?'TODO ':kind==='reading'?'TODO Read · ':'')+title+(labels.length?'  :'+labels.join(':')+':':'')+'\n';
  if(date||time||meeting||kind==='deadline')
    s+=(kind==='deadline'?'DEADLINE: ':meeting?'':'SCHEDULED: ')+'<'+stamp(date,time)+'>\n';
  s+=':PROPERTIES:\n:CREATED: ['+stamp(day(now),localTime(now))+']\n:END:\n';
  if(body.trim())s+=body.replace(/\r\n?/g,'\n').split('\n').map(l=>': '+l).join('\n')+'\n';
  return s;
}
/** Build text only. Consumers supply a strict file resolver for links and figures. */
export function snippet(kind,{path,title,body},text,base,resolvePath){
  const label=title.trim();
  if(/[\r\n\0\[\]]/.test(label)||label.length>160)throw Error('Enter a single short label without brackets.');
  const id=name=>{
    const seed=label.toLowerCase().replace(/[^a-z0-9\uAC00-\uD7A3]+/g,'-').replace(/^-|-$/g,'').slice(0,60)||name;
    let key=name+'-'+seed,n=1;
    while(text.includes(key))key=name+'-'+seed+'-'+(++n);
    return key;
  };
  if(kind==='file'||kind==='figure'){
    const p=path.trim();
    if(/[\[\]]/.test(p))throw Error('Use an ordinary file name without brackets.');
    if(!resolvePath||!resolvePath(base,p))throw Error('An approved relative path is required.');
    if(kind==='file')return '[[file:'+p+']['+(label||p.split('/').pop())+']]';
    if(!/\.(png|jpe?g|webp)$/i.test(p))throw Error('Use a PNG, JPEG or WebP figure.');
    return '#+name: '+id('fig')+'\n#+caption: '+(label||'Figure')+'\n[[file:'+p+']]\n';
  }
  if(kind==='python'){
    if(/^\s*(?:#\+end_src\b|\*+\s)/im.test(body))throw Error('Use a single source block without Org boundaries.');
    return '#+name: '+id('py')+'\n#+begin_src python :eval never\n'+(body||'# Write Python here.')+'\n#+end_src\n';
  }
  if(kind==='equation'){
    if(/\\(?:begin|end)\{equation\*?\}|\\label\s*\{|\\[\[\]]|\$\$|^(\s*#\+|\*+\s)/im.test(body))throw Error('Use the math body only. The label is added for you.');
    return '#+name: '+id('eq')+'\n'+(label?'#+caption: '+label+'\n':'')+'\\[\n'+(body.trim()||'y = a x + b')+'\n\\]\n';
  }
  throw Error('Choose an insertion type.');
}
// Accept the text dialect emitted by Copy entry, including 0.2.0 captures.
// Verify by reconstructing the whole entry before changing a draft or editor.
export function parseEntry(value){
  const invalid=()=>{throw Error('Use Copy entry for one Org Capture entry. For other text, paste manually into the editor.');};
  if(typeof value!=='string'||value.length>24000||value.includes('\0'))invalid();
  const raw=value.replace(/\r\n?/g,'\n').replace(/\n?$/,'\n');
  const lines=raw.slice(0,-1).split('\n');
  const head=lines.shift();
  if(!head.startsWith('* ')||head.length>600)invalid();
  const plan=lines[0]?.match(/^(?:(DEADLINE|SCHEDULED): )?<(\d{4}-\d\d-\d\d) [A-Z][a-z]{2}(?: (\d\d:\d\d))?>$/);
  if(plan)lines.shift();
  if(lines.shift()!==':PROPERTIES:')invalid();
  const made=lines.shift()?.match(/^:CREATED: \[(\d{4}-\d\d-\d\d) [A-Z][a-z]{2} (\d\d:\d\d)\]$/);
  if(!made||lines.shift()!==':END:'||lines.some(s=>!s.startsWith(': ')))invalid();
  const body=lines.map(s=>s.slice(2)).join('\n');
  const suffix=head.match(/  :((?:[\p{L}\p{N}_@-]{1,32}:){1,10})$/u);
  const title=head.slice(2,suffix?.index);
  const todo=title.startsWith('TODO ');
  const kind=plan&&plan[1]==='DEADLINE'?'deadline':plan&&!plan[1]?'event':
    todo?(title.startsWith('TODO Read · ')?'reading':'task'):'note';
  const date=plan?.[2]||'',time=plan?.[3]||'';
  const entry={kind,title:title.slice(kind==='reading'?12:todo?5:0),tags:suffix?suffix[1].slice(0,-1).split(':').join(' '):'',
    date,time,scheduled:!!plan,body,created:new Date(made[1]+'T'+made[2]+':00')};
  if(capture(entry,entry.created)!==raw)invalid();
  return {entry,raw};
}
