// Native, reversible Org links. The host chooses how to read or persist the two texts.
import {parseOrg,locate,figureLink} from './tools.js';
import {orgLeaf,normalizedText} from './returns.js';
import {literal} from './authoring.js';
const check=(ok,message)=>{if(!ok)throw Error(message);};
const prefix='#+title: Reading notes\n';
import {passageMarker as marker,attachedResult} from './attachments.js';
// Suppress the native discussion suffix only where the complete source
// line has that format. Never resolve a link or include an adjacent reply.
export function viewerExcerpt(text,from,to){
  check(Number.isSafeInteger(from)&&Number.isSafeInteger(to)&&from>=0&&from<to&&to<=text.length,
    'Select a passage in the current document.');
  const raw=text.slice(from,to);
  if(!raw.includes('<<wb-p-'))return raw;
  const start=text.lastIndexOf('\n',from-1)+1;
  const end=text.indexOf('\n',to);
  let at=start;
  return text.slice(start,end<0?text.length:end).split('\n').map(line=>{
    const a=at;at+=line.length+1;
    const match=marker.exec(line);
    const value=match?(match[1]||''):line;
    return value.slice(Math.max(0,from-a),Math.max(0,to-a));
  }).join('\n');
}
export function notesLeaf(name){
  orgLeaf(name);
  check(!/\.notes\.org$/i.test(name),'Add replies at the original passage.');
  return orgLeaf(name.slice(0,-4)+'.notes.org');
}
function pack(name,rows){
  return prefix+rows.map(r=>'\n* '+r.state+' '+r.tag+'\n:PROPERTIES:\n:CUSTOM_ID: wb-c-'+r.key+
    '\n:WB_SHA256: '+r.digest+'\n:END:\n\n[[file:'+name+'::wb-p-'+r.key+'][Back to text]]\n\n'+
    r.bodies.map(literal).join('\n\n')+'\n').join('');
}
function parseNotes(name,value){
  check(value.startsWith(prefix)&&value.length<=512000&&!/[\r\0]/.test(value),'Check the companion. It is not a supported notes file for this document.');
  const groups=value.slice(prefix.length).split('\n* ');
  check(groups.shift()===''&&groups.length<=200,'Review the companion headings. Up to 200 discussions are supported.');
  const rows=groups.map(s=>{
    const a=s.split('\n'),m=/^(TODO|DONE) (C[1-9]\d{0,3})$/.exec(a[0]);
    const key=/^:CUSTOM_ID: wb-c-([0-9a-f]{8,32})$/.exec(a[2])?.[1];
    const digest=/^:WB_SHA256: ([0-9a-f]{64})$/.exec(a[3])?.[1];
    check(m&&key&&digest,'Check the note label, ID and passage hash.');
    const bodies=a.slice(8,-1).join('\n').split('\n\n').map(section=>section.split('\n').map(l=>l.slice(2)).join('\n'));
    check(bodies.length<=64&&bodies.every(x=>x.trim()&&x.length<=4096),'Check the comment text and reply count.');
    return {state:m[1],tag:m[2],key,digest,bodies};
  });
  check(new Set(rows.map(r=>r.key)).size===rows.length&&new Set(rows.map(r=>r.tag)).size===rows.length,'Two notes share an ID or label.');
  check(pack(name,rows)===value,'An unsupported edit or changed backlink was found. Review the notes file without overwriting it.');
  return rows;
}
function allBlocks(doc){return [doc.preamble,...doc.headings.map(h=>h.blocks)].flat();}
function inline(b,line){
  return b?.kind==='paragraph'&&line.trim()&&!/^(?:\s|#|\||:|<<|\\|[-+]\s)/.test(line)&&!/\\\\\s*$/.test(line);
}
const structured=b=>b&&['math','table','source','quote','list'].includes(b.kind);
export async function inspectNotes({name,text,notes},hash){
  const side=notesLeaf(name),rows=notes===null?[]:parseNotes(name,notes);
  const doc=parseOrg(text),all=allBlocks(doc);
  const points=doc.lines.map((s,i)=>({line:i+1,m:marker.exec(s)})).filter(x=>x.m);
  check(!doc.warnings.length,'Review incomplete Org blocks before attaching comments.');
  check(points.length===rows.length&&points.every(p=>p.m[3]===side)&&
    (text.match(/<<wb-p-[a-f0-9]+>>/g)||[]).length===points.length,
    'The source links and notes disagree. Review both files before attaching a comment.');
  const sideDoc=parseOrg(notes||'');
  const targets=new Map();
  for(const b of all.filter(structured)){
    const output=attachedResult(doc.lines,b);
    targets.set((output?.end??b.lineEnd)+2,{b,output});
  }
  for(const r of rows){
    const hits=points.filter(p=>p.m[2]===r.key&&p.m[4]===r.tag);
    check(hits.length===1,'Missing or ambiguous source link for '+r.tag+'.');
    const {line,m}=hits[0],prose=m[1];
    const target=!prose&&doc.lines[line-2]===''&&targets.get(line);
    const b=prose?all.find(b=>b.lineStart<=line&&b.lineEnd>=line):target?.b;
    const validOutput=!target?.output||await hash(target.output.body)===target.output.digest;
    const passage=prose?inline(b,prose)&&prose:validOutput&&structured(b)&&b.raw;
    const destination=locate(sideDoc,'#wb-c-'+r.key);
    check(sideDoc.lines[destination-1]==='* '+r.state+' '+r.tag,'Review the target heading for '+r.tag+'.');
    const valid=!!passage&&await hash(passage)===r.digest;
    if(valid)r.passage=passage;
    Object.assign(r,{start:prose?line:b?.lineStart||line,line,noteLine:destination,stale:!valid,
      link:'file:'+side+'::#wb-c-'+r.key});
  }
  return {name,text,notes,rows,side,doc,all};
}
export async function editNote(pair,{line,body='',key,toggle=false},hash){
  const {name,side,doc,all}=pair;
  check(!pair.rows.some(r=>r.stale),'A linked passage changed. Review the original and companion before saving.');
  const rows=pair.rows.map(r=>({...r,bodies:[...r.bodies]}));
  const b=all.find(b=>b.lineStart<=line&&b.lineEnd>=line);
  let text=pair.text;
  const r=rows.find(r=>toggle?r.key===key:r.start===line||r.line===line||(structured(b)&&r.start===b.lineStart));
  if(toggle){
    check(r,'No matching discussion.');r.state=r.state==='TODO'?'DONE':'TODO';
  }else{
    const message=normalizedText(body,4096).trim();
    if(r){r.bodies.push(message);r.state='TODO';}
    else{
      check(/^[0-9a-f]{16,32}$/.test(key)&&!text.includes(key),'Use a unique passage ID.');
      const tag='C'+(1+Math.max(0,...rows.map(r=>Number(r.tag.slice(1)))));
      const source=text.split('\n'),token='<<wb-p-'+key+'>> [[file:'+side+'::#wb-c-'+key+']['+tag+']]';
      const plain=source[line-1],onLine=inline(b,plain);
      check(onLine||structured(b),'Choose a prose line, equation, list, table, quote or source block.');
      const digest=await hash(onLine?plain:b.raw);
      if(onLine){
        check(!figureLink(plain),'Comment on the original code or a description of the figure.');
        source[line-1]+=' '+token;
      }
      else {
        const output=attachedResult(source,b);
        if(output)check(await hash(output.body)===output.digest,'The saved result changed. Review it before attaching a comment.');
        const end=output?.end??b.lineEnd;
        const after=source.slice(end).join('\n');
        check(!/^\s*#\+results\b/i.test(after),'Comment on the text describing these results, keeping the block and its results together.');
        source.splice(end,0,'',token,'');
      }
      text=source.join('\n');
      rows.push({key,tag,state:'TODO',digest,bodies:[message]});
    }
  }
  check(text.length<=600000&&text.split('\n',14001).length<=14000,'This document exceeds the editor limit.');
  const result=await inspectNotes({name,text,notes:pack(name,rows)},hash);
  check(!result.rows.some(r=>r.stale),'The new anchor would move a discussion.');
  return result;
}
