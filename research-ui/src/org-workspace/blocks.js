// Pure Org edits. The host chooses when to send, run, write a file or move point.
import {treeAt,lineInsert,plotExample,nameFor} from './authoring.js';
import {attachedResult,unitEnd,passageMarker} from './attachments.js';
import {pythonAt} from './returns.js';
import {codeSummary} from '../org';

export const structures=Object.freeze({
  ai:'ai',py:'python',python:'python',plot:'plot',s:'src',q:'quote',e:'example'
});
const opening=/^#\+begin_(?:ai[ \t]*$|src[ \t]+python(?:[ \t]|$))/i;
const namePattern=/^#\+name:[ \t]*([a-z][a-z0-9_-]{0,70})[ \t]*$/i;
const member=(t,n)=>[...(t.heading?.blocks||t.doc.preamble)].find(x=>x.lineStart===n);
function bounds(text,plan){
  const next=text.slice(0,plan.from)+plan.insert+text.slice(plan.to);
  if(next.length>600000||next.split('\n',14001).length>14000)
    throw Error('This edit exceeds the Org reader limit.');
  return plan;
}

export function structurePlan(text,from,to,kind,{abbrev=false}={}){
  if(!Object.values(structures).includes(kind)||!Number.isInteger(to)||to<from||to>text.length)
    throw Error('Select one region or use a single cursor.');
  const t=treeAt(text,from);
  if(t.doc.warnings.length)throw Error(t.doc.warnings[0]+' Close the unfinished block first.');
  const blocks=t.heading?.blocks||t.doc.preamble;
  const line=t.starts[t.line-1],raw=t.doc.lines[t.line-1]||'';
  const unit=blocks.find(b=>b.kind==='source'&&b.lineStart<=t.line&&unitEnd(t.doc,b)>=t.line);
  const marker=passageMarker.test(raw);
  const affiliation=b=>b?.kind==='keyword'&&/^\s*#\+(name|header|headers|caption|attr_\w+|results):/i.test(b.raw);
  const wrap=from!==to&&!abbrev;
  if(abbrev){
    if(from!==line||to!==line+raw.length||!raw.startsWith('<')||structures[raw.slice(1)]!==kind||
       unit||!['paragraph','list'].includes(t.block?.kind))
      throw Error('Use the short form by itself on a line outside a block.');
  }else if(wrap){
    if(kind==='plot'||unit||marker||text.slice(from,to).length>64000||
        blocks.some(b=>b.startOffset<to&&b.endOffset>from&&!['paragraph','list'].includes(b.kind))||
        /^(?:[ \t]*(?:#\+|:\w+:|: |<<wb-p-)|\*+[ \t])/im.test(text.slice(line,to))||
        /\bwb-p-[a-f0-9]+>>/i.test(text.slice(line,to))||
        t.doc.headings.some(h=>t.starts[h.lineStart-1]>=from&&t.starts[h.lineStart-1]<to))
      throw Error('Choose ordinary text only, or insert a block on a blank line.');
  }else if(affiliation(t.block)){
    throw Error('Put point in the body below its name or caption.');
  }
  const py=kind==='python'||kind==='plot',ai=kind==='ai',src=kind==='src';
  const name=py||ai?nameFor(text,'',ai?'ai':kind==='plot'?'plot':'py'):'';
  const keyword=py?'src':kind;
  const start=(name?'#+name: '+name+'\n':'')+'#+begin_'+keyword+
      (py?' python :session wb :results output :exports both :eval never-export':src?' ':'');
  const body=wrap?text.slice(from,to).replace(/\n$/,''):kind==='plot'?plotExample:'';
  const full=start+'\n'+body+'\n#+end_'+keyword;
  let plan;
  if(wrap||abbrev){
    const lf=from>0&&text[from-1]!=='\n'?'\n':'';
    const end=to>0&&text[to-1]==='\n'||to<text.length&&text[to]!=='\n'?'\n':'';
    plan={from,to,insert:lf+full+end};
  }else if(!unit&&!raw.trim()&&!t.block){
    plan={from:line,to:line+raw.length,insert:full+(line+raw.length===text.length?'\n':'')};
  }else{
    let at=t.after;
    if(unit)at=t.starts[unitEnd(t.doc,unit)]??text.length;
    else if(t.heading?.lineStart===t.line){
      const drawer=blocks.find(b=>b.kind==='drawer'&&b.drawerName?.toUpperCase()==='PROPERTIES'&&
        t.doc.lines.slice(t.line,b.lineStart-1).every(l=>/^\s*(?:(?:DEADLINE|SCHEDULED|CLOSED):.*)?$/.test(l)));
      at=drawer?(t.starts[drawer.lineEnd]??text.length):t.bodyEnd;
    }else if(t.block)at=t.starts[unitEnd(t.doc,t.block)]??text.length;
    plan=lineInsert(text,at,full);
  }
  plan.cursor=plan.from+plan.insert.indexOf(start)+start.length+(src?0:1);
  return bounds(text,plan);
}

export function blockLocation(text,offset){
  const t=treeAt(text,offset);
  let b=t.block;
  if(b?.kind==='keyword'&&namePattern.test(b.raw))b=member(t,b.lineEnd+1);
  if(b?.kind!=='source'||!opening.test(b.raw.split('\n',1)[0]))return null;
  const ai=/^#\+begin_ai\b/i.test(b.raw);
  return {t,b,kind:ai?'ai':'python'};
}

// Retain the complete input and existing output together. Invalid results are
// refused before execution, even when the kernel could return a replacement.
export async function bindBlock(text,offset,digest){
  const location=blockLocation(text,offset);
  if(!location)throw Error('Place point inside an AI block or a Python source block.');
  const {t,b,kind}=location;
  if(t.doc.warnings.length)throw Error(t.doc.warnings[0]+' Resolve the ambiguous structure first.');
  const lines=t.doc.lines,prior=lines[b.lineStart-2]||'';
  const name=prior.match(namePattern)?.[1]||'';
  const begin=name?t.starts[b.lineStart-2]:b.startOffset;
  const bodyFrom=t.starts[b.lineStart],bodyTo=b.endOffset-lines[b.lineEnd-1].length-1;
  if(kind==='ai'){
    if(!/^#\+end_ai[ \t]*$/i.test(lines[b.lineEnd-1])||!b.body?.trim()||b.body.length>32000||
       /^[ \t]*(?:#\+(?:begin|end)_|\*+[ \t])/im.test(b.body)||
       t.doc.headings.some(h=>h.lineStart<b.lineStart&&h.lineEnd>=b.lineEnd&&/^COMMENT\b/.test(h.title)))
      throw Error('Use one complete AI block with a plain question of up to 32,000 characters.');
    if((/^ *#\+name:/i.test(prior)&&!name)||(name&&[...text.matchAll(/^#\+name:[ \t]*(\S+)/gim)]
      .filter(m=>m[1].toLowerCase()===name.toLowerCase()).length!==1))
      throw Error('Choose a unique, simple AI block name.');
    if(text.slice(bodyFrom,bodyTo)!==b.body)throw Error('Check the AI question boundaries.');
  }
  const source=kind==='python'?pythonAt(text,b.startOffset):{name,code:b.body,line:b.lineStart,at:b.endOffset};
  const attached=attachedResult(lines,b),tail=text.slice(b.endOffset);
  if(/^\s*#\+results(?:\[.*?\])?:/i.test(tail)&&(!attached||await digest(attached.body)!==attached.digest))
    throw Error('The previous result was edited or belongs to another tool. Preserve or move it first.');
  const end=attached?(t.starts[attached.end-1]+lines[attached.end-1].length):b.endOffset;
  return {...source,kind,begin,end,bodyFrom,bodyTo,unit:text.slice(begin,end),
    header:lines[b.lineStart-1],start:b.startOffset};
}

export async function matchBlock(text,bound,begin,digest){
  if(!Number.isInteger(begin)||begin<0||text.slice(begin,begin+bound.unit.length)!==bound.unit)
    throw Error('The input or previous result changed. Review the original instead.');
  const current=await bindBlock(text,begin+bound.start-bound.begin,digest);
  if(current.begin!==begin||current.unit!==bound.unit||current.kind!==bound.kind||current.code!==bound.code)
    throw Error('The original block boundaries changed. Review the original instead.');
  return current;
}

// A prefix or suffix edit moves point with the original input. Never search
// for a matching string elsewhere in the buffer, including identical copies.
export function moveBlock(begin,length,changes){
  if(begin==null)return null;
  let delta=0;
  for(const {from,to,inserted} of changes){
    if(to<=begin)delta+=inserted-(to-from);
    else if(from<begin+length)return null;
  }
  return begin+delta;
}

export function blockFold(text,offset){
  const t=treeAt(text,offset),b=t.block;
  if(!b)return null;
  if(b.lineStart===t.line&&/^\s*#\+begin_src(?:\s|$)/i.test(b.raw)){
    const range=codeSummary(t.doc,b);
    if(range)return {from:range.from,to:range.to};
    if(b.body?.trim())return null;
  }
  if(t.doc.warnings.length)return null;
  if((b.kind==='source'||b.kind==='quote'||b.kind==='comment')&&b.lineStart===t.line&&
     /^\s*#\+begin_/i.test(b.raw)&&b.lineEnd>b.lineStart){
    return {from:t.starts[t.line-1]+t.doc.lines[t.line-1].length,to:b.endOffset};
  }
  if(b.kind==='keyword'&&/^#\+results:/i.test(b.raw)){
    const source=(t.heading?.blocks||t.doc.preamble).find(v=>v.kind==='source'&&v.lineEnd===b.lineStart-2);
    const out=source&&attachedResult(t.doc.lines,source);
    if(out)return {from:b.endOffset,to:t.starts[out.end-1]+t.doc.lines[out.end-1].length};
  }
  return null;
}

// The structural subset of M-RET and C-RET. Keep affiliated source, results,
// drawers and links together. Never turn the inside of a block into a heading.
export function headingPlan(text,offset,afterTree=false){
  const t=treeAt(text,offset);
  if(t.doc.warnings.length)throw Error(t.doc.warnings[0]+' Close the unfinished block first.');
  const stars='*'.repeat(t.level||1)+' ';
  const row=t.doc.lines[t.line-1]||'',col=offset-t.starts[t.line-1];
  if(afterTree){
    const from=t.end,lf=from>0&&text[from-1]!=='\n'?'\n':'';
    const insert=lf+stars+'\n';
    return bounds(text,{from,to:from,insert,cursor:from+insert.length-1});
  }
  const blocks=t.heading?.blocks||t.doc.preamble;
  const line=t.heading?.lineStart===t.line;
  const list=row.match(/^(\s*)([-+]|\d{1,8}[.)])[ \t]+/);
  if((t.block&&!['paragraph','list'].includes(t.block.kind))||
     blocks.some(b=>b.kind==='source'&&t.line>=b.lineStart&&t.line<=unitEnd(t.doc,b))||
     (line&&/^\s*(?:(?:DEADLINE|SCHEDULED|CLOSED):|:PROPERTIES:)/i.test(t.doc.lines[t.line]||''))||
     /(^\s*(?:: |#\+|(?:DEADLINE|SCHEDULED|CLOSED):)|<<wb-p-|\[\[)/i.test(row))
    throw Error('Use C-Return to add a heading after this subtree.');
  if(col===0&&(line||list)){
    const insert=(list?.[0]||stars)+'\n';
    return bounds(text,{from:offset,to:offset,insert,cursor:offset+insert.length-1});
  }
  if(line&&col<t.level+1||list&&col<list[0].length)
    throw Error('Place point after the heading or list marker.');
  let label=stars;
  if(list){
    const bullet=list[2].replace(/^\d+/,n=>String(Number(n)+1));
    label=list[1]+bullet+' ';
  }
  const insert='\n'+label+(offset===text.length?'\n':'');
  return bounds(text,{from:offset,to:offset,insert,cursor:offset+1+label.length});
}
