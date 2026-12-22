// Text plans only. A host owns the editor, confirmation and every side effect.
import {parseOrg, day, stamp, localTime} from './tools.js';
import {unitEnd} from './attachments.js';

export const researchTemplates=Object.freeze({
  child:'Child heading',peer:'Peer heading',todo:'Task with date',metadata:'Missing document metadata',
  outline:'Research outline',question:'AI question',python:'Python calculation',plot:'Python figure',
  source:'Other source · inert',table:'Data table',quote:'Quoted passage',results:'Observation log'
});
export const plotExample=[
  'import matplotlib.pyplot as plt',
  'x = [0, 1, 2, 3, 4]',
  'y = [t**2 for t in x]',
  'fig, ax = plt.subplots(figsize=(5, 3), layout="constrained")',
  'ax.plot(x, y, "o-", color="#087967", linewidth=1.8)',
  'ax.set(xlabel="Input x", ylabel="Square of x", title="A small calculation")',
  'ax.grid(alpha=0.2)',
  'print("Sum of squares", sum(y))',
  'plt.show()'
].join('\n');

export function treeAt(text,offset){
  if(typeof text!=='string'||/[\r\0]/.test(text)||text.length>600000||text.split('\n',14001).length>14000||
    !Number.isInteger(offset)||offset<0||offset>text.length)throw Error('Use one position in bounded LF Org text.');
  const doc=parseOrg(text), starts=[0];
  for(const match of text.matchAll(/\n/g))starts.push(match.index+1);
  const line=text.slice(0,offset).split('\n').length;
  const heading=doc.headings.findLast(h=>starts[h.lineStart-1]<=offset&&(starts[h.lineEnd]===undefined||offset<starts[h.lineEnd]||h.lineEnd===doc.lines.length));
  const blocks=heading?.blocks||doc.preamble;
  const block=blocks.find(b=>b.lineStart<=line&&b.lineEnd>=line);
  const endOf=n=>n>=doc.lines.length?text.length:starts[n];
  const bodyFrom=heading?endOf(heading.lineStart):0;
  const bodyTo=endOf((heading?.children||doc.sections)[0]?.lineStart-1||((heading?.children||doc.sections).length?0:doc.lines.length));
  const start=heading?starts[heading.lineStart-1]:0;
  const end=heading?endOf(heading.lineEnd):bodyTo;
  const bodyEnd=Math.min(bodyTo,end);
  return {doc,line,block,heading,level:heading?.level||0,start,end,bodyFrom,bodyEnd,
    body:text.slice(bodyFrom,bodyEnd),subtree:text.slice(start,end),after:endOf(block?.lineEnd||line),starts};
}

export function lineInsert(text,from,value){
  if(!Number.isInteger(from)||from<0||from>text.length||from>0&&from<text.length&&text[from-1]!=='\n')
    throw Error('A complete line boundary is required.');
  const before=from===0?'':text[from-1]!=='\n'?'\n\n':from===1||text[from-2]==='\n'?'':'\n';
  const insert=before+value.replace(/\n+$/,'')+'\n'+(from<text.length&&text[from]!=='\n'?'\n':'');
  if(text.length+insert.length>600000||(text+insert).split('\n',14001).length>14000)
    throw Error('This edit exceeds the reader limit. Use a smaller document or a linked answer.');
  return {from,to:from,insert,cursor:from+insert.length};
}
export function lineTitle(value,fallback){
  const label=(value||'').trim()||fallback;
  if(!label||label.length>160||/[\0-\x1f\x7f\[\]<>]|(?:^|\s):\S+:$/.test(label))
    throw Error('Use a short, single-line title without links or tags.');
  return label;
}
export function literal(text){return text.split('\n').map(s=>': '+s).join('\n');}
export function nameFor(text,value,defaultName) {
  const name=value.trim()||defaultName;
  if(!/^[a-zA-Z][a-zA-Z0-9_-]{0,62}$/.test(name))throw Error('Start the name with a letter. Use letters, digits, - and _.');
  const used=new Set([...text.matchAll(/^[ \t]*#\+name:[ \t]*(\S+)/gim)].map(m=>m[1].toLowerCase()));
  let n=1,key=name;
  while(used.has(key.toLowerCase()))key=name+'-'+(++n);
  return key;
}
export function templatePlan(text,offset,{kind,title='',author='',body='',name='',language='text',date='',time='',now=new Date()}){
  const t=treeAt(text,offset), made='['+stamp(day(now),localTime(now))+']';
  if(!Object.hasOwn(researchTemplates,kind)||/[\0\r]/.test(body)||body.length>64000)
    throw Error('Choose a template with up to 64,000 characters of plain text.');
  if(t.doc.warnings.length)throw Error(t.doc.warnings[0]+' Check the structure before inserting.');
  const stars='*'.repeat(t.level+1), peer='*'.repeat(Math.max(1,t.level));
  const created=':PROPERTIES:\n:CREATED: '+made+'\n:END:';
  let at=t.after,s='',cursor;
  const label=()=>lineTitle(title,researchTemplates[kind]);
  if(kind==='metadata'){
    const found=new Set([t.doc.preamble,...t.doc.headings.map(h=>h.blocks)].flat().filter(b=>b.kind==='keyword')
      .map(b=>b.raw.trim().split(':')[0].toLowerCase()));
    const meta={title:lineTitle(title,'Research notes'),...(author.trim()?{author:lineTitle(author,'Author')}:{ }),
      date:date?stamp(date).slice(0,10):day(now),language:'en',options:'toc:2 ^:nil',startup:'showall'};
    s=Object.entries(meta).filter(([key])=>!found.has('#+'+key)).map(([k,v])=>'#+'+k+': '+v).join('\n');
    if(!s)throw Error('This document already has these metadata fields.');
    at=0;
  }else if(['peer','child','todo','outline','question','results'].includes(kind)){
    at=t.end;
    const due=kind==='todo'&&date?'SCHEDULED: <'+stamp(date,time)+'>\n':'';
    s=(kind==='peer'?peer:stars)+' '+(kind==='todo'?'TODO ':kind==='question'?'Question · ':'')+label()+'\n'+due+created+'\n';
    if(kind==='outline')s+=['Question','Method','Observations','Interpretation','Next steps','References'].map(h=>'\n'+stars+'* '+h+'\n').join('');
    if(kind==='question')s+='\n'+literal(body.trim()||'What should we check next?');
    if(kind==='results')s+='\n| Time | Condition | Observation |\n|------+-----------+-------------|\n| '+made+' | | |';
  }else if(kind==='table'){
    s='#+name: '+nameFor(text,name,'data')+'\n#+caption: '+label()+'\n| Condition | Estimate | Unit |\n|-----------+----------+------|\n| | | |';
  }else if(kind==='quote'){
    s='#+begin_quote\n'+literal(body.trim()||'Add a passage and its source.')+'\n#+end_quote';
  }else{
    const py=kind!=='source',lang=py?'python':language;
    if(!/^[a-zA-Z][a-zA-Z0-9_+.-]{0,30}$/.test(lang))throw Error('Enter one source language.');
    if(/^[ \t]*(?:#\+|\*+\s|:\w+:)/im.test(body))throw Error('Remove Org directives and heading boundaries from the block.');
    const code=body||(!py?'Add source here.':kind==='plot'?plotExample:'values = [1, 2, 3]\nprint(sum(values))');
    s='#+name: '+nameFor(text,name,py?(kind==='plot'?'figure':'calc'):'example')+'\n#+begin_src '+lang+
      (py?' :session wb :results output replace :exports both :eval never-export':' :eval never')+'\n'+code+'\n#+end_src';
    cursor=s.indexOf('\n',s.indexOf('#+begin_src'))+1;
  }
  // An affiliated name or property drawer must stay attached to its owner.
  if(at===t.after&&t.block?.kind==='keyword'&&/^\s*#\+(name|header|caption|attr_\w+):/i.test(t.block.raw)&&kind!=='metadata')
    throw Error('Move to the body below the name, caption or header.');
  if(at===t.after&&t.heading?.lineStart===t.line&&kind!=='metadata'){
    const drawer=t.heading.blocks[0];
    at=drawer?.kind==='drawer'?t.starts[drawer.lineEnd]??text.length:t.bodyEnd;
  }
  if(['python','plot','source','table','quote'].includes(kind)){
    for(const block of (t.heading?.blocks||t.doc.preamble)){
      if(block.lineStart>t.line)break;
      const end=unitEnd(t.doc,block);
      if(end>block.lineEnd&&t.line<=end){
        at=t.starts[end]??text.length;
        break;
      }
    }
  }
  const plan=lineInsert(text,at,s);
  if(cursor!==undefined)plan.cursor=at+plan.insert.indexOf('#+name:')+cursor;
  return plan;
}
