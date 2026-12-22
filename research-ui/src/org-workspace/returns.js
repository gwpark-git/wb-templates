import {managedFigure,figureLink} from '../org';
import {treeAt,lineInsert,literal} from './authoring.js';

export function orgLeaf(name){
  if(typeof name!=='string'||!/^[\p{L}\p{N}_][\p{L}\p{M}\p{N}_. ()-]*\.org$/iu.test(name)||
    new TextEncoder().encode(name).length>180)throw Error('Use an ordinary Org filename without link syntax (up to 180 bytes).');
  return name;
}
export function normalizedText(value,limit=400000){
  if(typeof value!=='string'||!value.trim()||value.length>limit||/[\0-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(value))
    throw Error('Review the original text. This response is empty, oversized or contains control characters.');
  return value.replace(/\r\n?/g,'\n').trimEnd();
}
const inert=line=>line.replace(/\[\[/g,'[ [').replace(/<</g,'< <').replace(/\{\{\{/g,'{ { {')
  .replace(/@@/g,'@ @').replace(/\b(src_[\w+-]+|call_[\w+-]+)(?=\[|\{|\()/gi,'$1 ')
  .replace(/((?:^|\s)(?:Local Variables|End)):/ig,'$1 ·').replace(/-\*-/g,'- * -');
const codeLine=line=>/^\s*(?:\*+\s|#\+|,+(?:\*|#\+))/.test(line)?','+line:line;
const fence=/^\s*(\x60{3,}|~{3,})[ \t]*([A-Za-z0-9_+.-]*)[ \t]*$/;
const heading=/^(#{1,12}|\*{1,12})[ \t]+(.+)$/;
export function nestAnswer(value,parent){
  if(!Number.isInteger(parent)||parent<0||parent>64)throw Error('Choose a shallower answer heading.');
  const output=[], levels=[];
  let open='',display='';
  for(const raw of normalizedText(value).split('\n')){
    const line=inert(raw);
    if(open){
      if(open==='org'?/^\s*#\+end_src\s*$/i.test(line):line.trim()[0]===open[0]&&line.trim().length>=open.length&&[...line.trim()].every(x=>x===open[0])){
        output.push('#+end_src');open='';
      }else output.push(codeLine(line));
      continue;
    }
    const match=line.match(fence),src=line.match(/^\s*#\+begin_src\s+([A-Za-z0-9_+.-]+)(?:\s.*)?$/i);
    if(!display&&(match||src)){
      open=match?.[1]||'org';
      const language=(match?.[2]||src?.[1]||'text').slice(0,32);
      output.push('#+begin_src '+language+' :eval never :tangle no :exports code');
      continue;
    }
    const h=!display&&line.match(heading);
    if(h){
      const size=h[1].length;
      while(levels.length&&levels.at(-1)>=size)levels.pop();
      levels.push(size);
      let title=h[2].trim().replace(/(\s):([^\s:]+:)+\s*$/,'$1').trim()||'Section';
      if(/^(?:[A-Z_]{2,}|COMMENT)\b/.test(title))title='· '+title;
      output.push('*'.repeat(parent+levels.length)+' '+title);
      continue;
    }
    if(!display&&/^\s*(\$\$|\\\[)\s*$/.test(line))display=line.trim()==='$$'?'$$':'\\]';
    else if(display&&line.trim()===display)display='';
    const directive=/^\s*(?:#(?:\+|\s|$)|:|(?:SCHEDULED|DEADLINE|CLOSED|CLOCK):|\*+\s|\\(?:input|include|write|openout|usepackage)\b)/i.test(line);
    output.push(directive?': '+line:line);
  }
  if(open)output.push('#+end_src');
  return output.join('\n');
}

export function answerPlan({text,offset,name,operation,question,answer,placement='auto',mode='Discuss',model='AI'}){
  if(!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(operation)||typeof answer!=='string'||
    !/^[a-zA-Z0-9._ -]{1,60}$/.test(mode)||!/^[a-zA-Z0-9._ -]{1,80}$/.test(model)||
    !['auto','child','file'].includes(placement))throw Error('Check the operation, task and placement.');
  if(text.includes('wb-q-'+operation))throw Error('This answer is already linked to this document.');
  const tree=treeAt(text,offset);
  if(tree.doc.warnings.length)throw Error(tree.doc.warnings[0]+' Review the document structure first.');
  const query=normalizedText(question,32000);
  const external=placement==='file'||(placement==='auto'&&(answer.length>4800||answer.split('\n').length>90));
  const stars='*'.repeat(tree.level+1);
  const id='wb-q-'+operation,aid='wb-a-'+operation;
  const props=key=>':PROPERTIES:\n:CUSTOM_ID: '+key+'\n:END:';
  const root=stars+' Request · '+mode+'\n'+props(id)+'\n\n'+literal(inert(query))+'\n\n';
  const response='Answer · '+model;
  let document, branch;
  if(external){
    orgLeaf(name);
    const file=orgLeaf(name.slice(0,-4)+'.answer-'+operation+'.org');
    const body='#+title: '+response+'\n\n* '+response+'\n'+props(aid)+
      '\n\n[[file:'+name+'::#'+id+'][Back to request]]\n\n'+nestAnswer(answer,1)+'\n';
    if(body.split('\n').length>14000)throw Error('Use Copy original for this very long response.');
    document={name:file,text:body};
    branch=root+stars+'* '+response+'\n[[file:'+file+'::#'+aid+'][Read answer]]';
  }else{
    branch=root+stars+'* '+response+'\n'+props(aid)+'\n\n'+nestAnswer(answer,tree.level+2);
  }
  return {...lineInsert(text,tree.end,branch),document,level:tree.level+1};
}

export function pythonAt(text,offset){
  const tree=treeAt(text,offset);
  let b=tree.block;
  if(b?.kind==='keyword'&&/^\s*#\+name:/i.test(b.raw))
    b=(tree.heading?.blocks||tree.doc.preamble).find(x=>x.lineStart===b.lineEnd+1);
  if(tree.doc.warnings.length||b?.kind!=='source'||b.language?.toLowerCase()!=='python'||
    !/^#\+begin_src[ \t]+python(?:\s|$)/i.test(b.raw)||!/^#\+end_src\s*$/i.test(b.raw.split('\n').at(-1)))
    throw Error('Place the cursor in a complete, top-level Python source block or on its name.');
  // Never interpret inherited Babel arguments or evaluate an AI answer block.
  if(/^[ \t]*(?:#\+property:\s*header-args|:header-args|#\+header[s]?:|#\+setupfile:)/im.test(text))
    throw Error('This document uses additional header settings. Review those in a Babel editor.');
  if(/^\s*#\+begin_(?:comment|example|export|quote)\b/im.test(b.raw)||/^\*+\s/m.test(b.body||'')||
    tree.doc.headings.some(h=>h.lineStart<b.lineStart&&h.lineEnd>=b.lineEnd&&/^COMMENT\b/.test(h.title)))
    throw Error('Do not run a commented or ambiguous block.');
  const tokens=b.raw.split('\n')[0].trim().split(/\s+/).slice(2);
  const flags=new Map();
  while(tokens.length){
    const key=tokens.shift(),values=[];
    while(tokens.length&&!tokens[0].startsWith(':'))values.push(tokens.shift());
    if(flags.has(key)||!key.startsWith(':'))throw Error('Use one setting for each Python header.');
    flags.set(key,values.join(' '));
  }
  for(const [key,value] of flags){
    const supported={':eval':['never-export','query','query-export','yes'],':session':['wb'],':results':['output replace','output','replace'],':exports':['both','code','results','none']};
    if(!supported[key]?.includes(value))throw Error('Run refused for '+key+' '+value+'. Use the Python template or review in a Babel editor.');
  }
  const nameLine=tree.doc.lines[b.lineStart-2]||'';
  const name=nameLine.match(/^#\+name:[ \t]*([a-z][a-z0-9_-]{0,70})\s*$/i)?.[1];
  if(/^ *#\+name:/i.test(nameLine)&&!name)throw Error('Use a simple block name.');
  if(name&&[...text.matchAll(/^#\+name:[ \t]*(\S+)/gim)].filter(m=>m[1].toLowerCase()===name.toLowerCase()).length!==1)
    throw Error('Choose a unique Python block name.');
  if(!b.body?.trim()||b.body.length>96000)throw Error('Use a nonempty Python block of at most 96,000 characters.');
  return {code:b.body,name:name||'',at:b.endOffset,line:b.lineStart};
}

export async function resultPlan(text,block,output,files,digest){
  if(!Array.isArray(files)||files.some(f=>!managedFigure(f)))throw Error('Check the figure names.');
  const body=[output.trim()?literal(inert(normalizedText(output,120000))):'',...files.map(f=>'[[file:'+f+']]')].filter(Boolean).join('\n')||': (no output)';
  const mark='#+RESULTS:'+(block.name?' '+block.name:'');
  const hash=await digest(mark+'\n'+body);
  const insert='\n\n'+mark+'\n'+body+'\n# wb-result '+hash;
  const tail=text.slice(block.at);
  let to=block.at;
  if(/^\s*#\+results(?:\[.*?\])?:/i.test(tail)){
    const old=/^\n\n(#\+RESULTS:[^\n]*\n[\s\S]*?)\n# wb-result ([a-f0-9]{64})(?=\n|$)/.exec(tail);
    if(!old||!old[1].startsWith(mark+'\n')||
       old[1].split('\n').slice(1).some(l=>!/^: /.test(l)&&!figureLink(l))||
       await digest(old[1])!==old[2])
      throw Error('Existing results were edited or belong to another tool. Copy or move them before inserting.');
    to+=old[0].length;
  }
  if(text.length-(to-block.at)+insert.length>600000||(text.slice(0,block.at)+insert+text.slice(to)).split('\n',14001).length>14000)
    throw Error('Keep these results outside this large document.');
  return {from:block.at,to,insert,cursor:block.at+insert.length};
}
