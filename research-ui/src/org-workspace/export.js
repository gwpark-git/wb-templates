// An Org reading copy is assembled from a checked buffer. No directives,
// dependencies, remote images or raw HTML are evaluated during rendering.
import {parseOrg,aiQuestion,resultLines,figureLink} from '../org';
import {orgPictures,pictureParts} from './pictures';
import {parseOrgInline} from '../inline';
import {extractEquations} from '../equations';
import {renderMathDocument} from '../math-renderer';
import {locate} from './tools.js';
const esc=s=>String(s??'').replace(/[<>"'&]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const svg=t=>typeof t==='string'?esc(t):'<'+t.tag+Object.entries(t.attributes).map(([k,v])=>' '+k+'="'+esc(v)+'"').join('')+'>'+t.children.map(svg).join('')+'</'+t.tag+'>';
const imageLink=/^\s*\[\[file:([^\]\n]+\.(?:png|jpe?g|webp))\](?:\[([^\]\n]*)\])?\]\s*$/i;

const records=new WeakMap();

/** Enumerate possible figures without loading them. resolvePath is a synchronous host policy. */
export function plan(text,path,resolvePath){
  if(typeof text!=='string'||text.length>600000||text.includes('\0')||text.split('\n',14001).length>14000)
    throw Error('Use bounded plain text for an Org reading copy.');
  const document=parseOrg(text), embedded=orgPictures(document);
  const items=[],files=new Set(),omissions=[];
  const metadata={};
  let hidden=Infinity;
  function blocks(list){
    let caption='',name='';
    for(const block of list.flatMap(b=>{
      const spans=embedded.get(b);
      if(!spans||b.kind==='source'&&/:exports\s+(?:none|results)\b/i.test(document.lines[b.lineStart-1]))return [b];
      const result=resultLines(document,b);
      const parts=pictureParts((result?.text??b.raw).split(/\r\n?|\n/),b.lineStart,spans);
      const blocks=parts.map(p=>({...b,lineStart:p.lineStart,lineEnd:p.lineEnd,raw:p.text||'',
        embedded:p.image,fixed:result&&!p.image,label:result&&p.lineStart===b.lineStart?result.label:''}));
      if(result?.pictures.length)blocks.push({...b,lineStart:result.start,raw:result.pictures.join('\n')});
      return blocks;
    }).flatMap(b=>{
      if(b.embedded||b.fixed||b.kind!=='paragraph'||!b.raw.includes('\n'))return [b];
      const lines=b.raw.split('\n');
      if(!lines.some(line=>imageLink.test(line)))return [b];
      const parts=[];let start=0;
      const push=end=>{
        if(start<end)parts.push({...b,raw:lines.slice(start,end).join('\n'),lineStart:b.lineStart+start,lineEnd:b.lineStart+end-1});
        start=end;
      };
      lines.forEach((line,i)=>{if(imageLink.test(line)){push(i);push(i+1);}});
      push(lines.length);return parts;
    })){
      if(block.kind==='keyword'){
        const m=block.raw.match(/^\s*#\+(\w+):\s*(.*?)\s*$/);
        const key=m?.[1].toLowerCase();
        if(key==='name')name=m[2];
        else if(key==='caption')caption=m[2];
        else if(['date','author','language'].includes(key)&&block.lineStart<(document.headings[0]?.lineStart||Infinity))metadata[key]=m[2];
        else if(key==='results'&&(/^: /.test(document.lines[block.lineEnd]||'')||figureLink(document.lines[block.lineEnd]||'')))name='';
        else if(['include','call','setupfile','html','html_head','results'].includes(key))omissions.push('Directive on line '+block.lineStart+' was not followed.');
        continue;
      }
      const pic=block.kind==='paragraph'&&block.raw.match(imageLink);
      let file;
      if(pic){
        try{file=resolvePath?.(path,pic[1]);
          if(!file||typeof file!=='string')throw Error('Missing host approval.');
          files.add(file);}
        catch{omissions.push('Check the local figure path on line '+block.lineStart+'.');}
      }
      if(!['drawer','comment'].includes(block.kind))items.push({block,caption:caption||pic?.[2]||'',file,pic,name});
      name='';caption='';
    }
  }
  blocks(document.preamble);
  for(const heading of document.headings){
    if(heading.level<=hidden)hidden=Infinity;
    if(hidden===Infinity&&(/^COMMENT(?:\s|$)/.test(heading.title)||heading.tags.some(t=>['noexport','archive'].includes(t.toLowerCase()))))hidden=heading.level;
    if(heading.level>=hidden)continue;
    items.push({heading});blocks(heading.blocks);
  }
  const handle=Object.freeze({title:document.title,embedded:items.filter(i=>i.block?.embedded).length,questions:items.some(i=>i.block&&aiQuestion(i.block)),files:Object.freeze([...files]),metadata:Object.freeze(metadata)});
  records.set(handle,{document,items,metadata,omissions,drawings:new Map()});
  return handle;
}

/** The export contains only freshly rasterized PNG pixels. Raw XML, the
 * source data URI and external resources never enter a reading copy. */
export async function preparePictures(handle){
  const model=records.get(handle);
  if(!model)throw Error('Use an existing reading plan.');
  if(model.drawings.size===handle.embedded)return;
  const drawings=new Map();
  let total=0;
  for(const {block} of model.items){
    const pic=block?.embedded;
    if(!pic)continue;
    const image=new Image();
    image.src=pic.src;
    try{await image.decode();}
    catch{throw Error('Check the embedded image on line '+block.lineStart+' before sharing.');}
    const canvas=document.createElement('canvas');
    const scale=Math.min(2,4096/pic.width,4096/pic.height,Math.sqrt(6000000/(pic.width*pic.height)));
    canvas.width=Math.max(1,Math.floor(pic.width*scale));canvas.height=Math.max(1,Math.floor(pic.height*scale));
    const ctx=canvas.getContext('2d');
    if(!ctx)throw Error('This browser cannot prepare embedded figures.');
    ctx.drawImage(image,0,0,canvas.width,canvas.height);
    const png=canvas.toDataURL('image/png');canvas.width=canvas.height=0;
    if(!png.startsWith('data:image/png;base64,iVBORw0KGgo')||(total+=png.length)>30000000)
      throw Error('Use fewer or smaller embedded figures.');
    drawings.set(block,png);
  }
  model.drawings=drawings;
}

// The source tree stays private to this module. Only selected, host-decoded PNGs
// can become images. Text, links and math follow separate escaping rules.
export function printHTML(handle,{title,code=false,questions=false,tasks=true,author=false,images=new Map(),numbered=true}={}){
  const model=records.get(handle);
  if(!model||typeof title!=='string'||!title.trim()||title.length>512)throw Error('Choose a valid reading plan and title.');
  if(!(images instanceof Map)||images.size+handle.embedded>24)throw Error('Select up to 24 figures per edition.');
  if(model.drawings.size!==handle.embedded)throw Error('Prepare the embedded figures before making this reading copy.');
  let bytes=0;
  for(const src of model.drawings.values())bytes+=src.length;
  const approved=new Map();
  for(const [path,data] of images){
    if(!handle.files.includes(path)||typeof data!=='string'||(bytes+=data.length)>30000000||
      !/^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/]+=*$/.test(data))
      throw Error('Use a selected local PNG from the approved image resolver.');
    approved.set(path,data);
  }
  const {document:org,metadata}=model;
  const lists={Sections:[],Tasks:[],'Figures and tables':[],Equations:[]};
  const notes=[...model.omissions,...org.warnings],content=[],names=new Map(),placed=new Map(),counts=[];
  const ids=new Map();
  for(const item of model.items){
    const key=item.heading?.explicitId||item.name;
    if(key)ids.set(key,(ids.get(key)||0)+1);
  }
  const stable=(key,kind,n)=>ids.get(key)===1&&/^[a-zA-Z][a-zA-Z0-9._:-]{0,99}$/.test(key)&&
    key!=='top'&&!/^(?:sec|obj)-\d+$/.test(key)?key:kind+'-'+n;
  const alias=(name,id)=>{if(name)names.set(name,names.has(name)?null:id);};
  for(const item of model.items){
    const {heading,block,name}=item;
    if(heading){
      const id=stable(heading.explicitId,'sec',heading.lineStart);placed.set(heading.lineStart,id);
      alias(heading.title,id);alias('*'+heading.title,id);
      if(heading.explicitId)alias('#'+heading.explicitId,id);
    }else if(name&&(['math','table'].includes(block.kind)||item.pic||block.embedded)){
      alias(name,stable(name,'obj',block.lineStart));
    }
  }
  function toc(group,id,label,depth=1){
    lists[group].push('<a class="d'+Math.min(5,depth)+'" href="#'+id+'">'+esc(label)+'</a>');
  }
  function rich(tokens){
    return tokens.map(t=>{
      if(t.kind==='text')return esc(t.value);
      if(t.kind==='target')return esc(t.value);
      if(t.kind==='link'){
        const dest=t.target;
        const text=t.children?rich(t.children):esc(t.value);
        if(/^https?:\/\//i.test(dest)){
          try{
            const u=new URL(dest);
            if(!u.username&&!u.password&&!u.search&&!u.hash)return '<a rel="noopener noreferrer" href="'+esc(u.href)+'">'+text+'</a>';
          }catch{}
          return t.children?text:'[web address omitted]';
        }
        let id=names.get(dest);
        if(!id&&!dest.startsWith('file:'))try{id=placed.get(locate(org,dest));}catch{}
        if(id)return '<a href="#'+id+'">'+text+'</a>';
        return t.children?text:'[local reference omitted]';
      }
      const tag=({code:'code',verbatim:'code',bold:'strong',italic:'em',underline:'u',strike:'s'})[t.kind];
      return tag?'<'+tag+'>'+(t.children?rich(t.children):esc(t.value))+'</'+tag+'>':esc(t.value);
    }).join('');
  }
  function formula(eq,rendered){
    const r=rendered.get(eq.id);
    if(!r?.tree){notes.push('A formula is shown as TeX.');return '<code>'+esc(eq.source)+'</code>';}
    if(r.diagnostics.length)notes.push('Review the formula rendering before sharing.');
    return '<span class="math" role="math" aria-label="'+esc(eq.latex)+'">'+svg(r.tree)+'</span>';
  }
  function inline(s){
    const eq=extractEquations(s),chunks=[];let pos=0;
    const rendered=eq.length?renderMathDocument(eq):new Map();
    for(const e of eq){
      chunks.push(rich(parseOrgInline(s.slice(pos,e.startOffset))),formula(e,rendered));
      pos=e.endOffset;
    }
    return chunks.join('')+rich(parseOrgInline(s.slice(pos)));
  }
  const eqs=model.items.filter(x=>x.block?.equation).map(x=>x.block.equation);
  const rendered=renderMathDocument(eqs);
  let fig=0,tbl=0,eqno=0;
  for(const item of model.items){
    const {heading:h,block:b,caption,name}=item;
    if(h){
      const depth=Math.min(6,h.level+1),id=placed.get(h.lineStart);
      counts.length=h.level;
      for(let i=0;i<counts.length-1;i++)if(!counts[i])counts[i]=1;
      counts[h.level-1]=(counts[h.level-1]||0)+1;
      const number=numbered?counts.join('.')+'  ':'';
      toc('Sections',id,number+h.title,h.level);
      if(h.todo&&tasks)toc('Tasks',id,h.todo+' · '+h.title);
      content.push('<h'+depth+' id="'+id+'">'+(h.todo&&tasks?'<small>'+esc(h.todo)+'</small> ':'')+esc(number)+inline(h.title)+'</h'+depth+'>');
      continue;
    }
    const id=stable(name,'obj',b.lineStart);
    const title=caption||name||b.embedded?.alt;
    function captionFor(label,group){
      const full=label+(title?' · '+title:'');toc(group,id,full);
      return '<figcaption>'+esc(full)+'</figcaption>';
    }
    const output=resultLines(org,b);
    if(b.label)content.push('<small>'+esc(b.label)+'</small>');
    if(b.embedded){
      content.push('<figure id="'+id+'"><img src="'+model.drawings.get(b)+'" alt="'+esc(b.embedded.alt)+'">'+captionFor('Figure '+(++fig),'Figures and tables')+'</figure>');
    }else if(b.fixed){
      if(b.raw.trim())content.push('<pre class="result">'+esc(b.raw)+'</pre>');
    }else if(aiQuestion(b)){
      if(questions===true)content.push('<blockquote class="question"><small>AI question</small><p>'+esc(b.body)+'</p></blockquote>');
    }else if(output){
      content.push('<small>'+esc(output.label)+'</small><pre class="result">'+esc(output.text)+'</pre>');
    }else if(item.pic){
      const src=approved.get(item.file);
      const img=src?'<img src="'+src+'" alt="'+esc(title||'Local figure')+'">':'<p class="missing">Image omitted from this edition.</p>';
      content.push('<figure id="'+id+'">'+img+captionFor('Figure '+(++fig),'Figures and tables')+'</figure>');
    }else if(b.kind==='table'){
      const sep=b.rows.findIndex(row=>row.separator);
      let table='<table>';
      for(const [i,row] of b.rows.entries()){
        if(row.separator)continue;
        const tag=i<sep?'th':'td';
        table+='<tr>'+row.cells.map(c=>'<'+tag+'>'+inline(c)+'</'+tag+'>').join('')+'</tr>';
      }
      content.push('<figure id="'+id+'">'+table+'</table>'+captionFor('Table '+(++tbl),'Figures and tables')+'</figure>');
    }else if(b.kind==='math'){
      // Keep an author's TeX box. The container has no second frame.
      content.push('<figure class="display" id="'+id+'">'+formula(b.equation,rendered)+captionFor('Equation '+(++eqno),'Equations')+'</figure>');
    }else if(b.kind==='source'){
      const first=b.raw.split('\n')[0];
      if(!/^#\+begin_(src|example|verse)\b/i.test(first.trim())||/:exports\s+(?:none|results)\b/i.test(first)){
        notes.push('Source omitted on line '+b.lineStart+'.');continue;
      }
      if(code)content.push('<pre><code>'+esc(b.body)+'</code></pre>');
    }else if(b.kind==='quote')content.push('<blockquote>'+inline(b.body||'')+'</blockquote>');
    else if(b.kind==='rule')content.push('<hr>');
    else if(b.kind==='list'){
      const lines=b.raw.split('\n');
      let items=[];
      for(const line of lines){
        if(/^\s*(?:[-+]|\d+[.)])\s+/.test(line))items.push(line.replace(/^\s*(?:[-+]|\d+[.)])\s+/,''));
        else if(items.length)items[items.length-1]+=' '+line.trim();
      }
      const tag=/^\s*\d+[.)]/.test(b.raw)?'ol':'ul';
      content.push('<'+tag+'>'+items.map(x=>'<li>'+inline(x)+'</li>').join('')+'</'+tag+'>');
    }else if(b.kind==='paragraph'){
      const value=tasks?b.raw:b.raw.replace(/^\s*(?:(?:SCHEDULED|DEADLINE|CLOSED):[^\n]*\n?)+/,'');
      if(value.trim())content.push('<p>'+inline(value)+'</p>');
    }
  }
  const menu=Object.entries(lists).filter(([,v])=>v.length).map(([label,links])=>'<details open><summary>'+label+'</summary>'+links.join('')+'</details>').join('');
  const by=[author&&metadata.author,metadata.date].filter(Boolean).join(' · ');
  const lang=/^[a-zA-Z-]{2,12}$/.test(metadata.language||'')?metadata.language:'en';
  const html='<!doctype html><html lang="'+lang+'"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
    '<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'+
    '<title>'+esc(title)+'</title><style>'+CSS+'</style></head><body><nav aria-label="On this page"><a class="top" href="#top">'+esc(title)+'</a>'+menu+'</nav>'+
    '<main id="top"><header><h1>'+esc(title)+'</h1>'+(by?'<p>'+esc(by)+'</p>':'')+'</header>'+content.join('')+
    '<footer><a href="#top">Back to top</a> · Org reading copy</footer></main></body></html>';
  if(html.length>36000000)throw Error('Use fewer or smaller figures in this edition.');
  return {html,notes:[...new Set(notes)],counts:{fig,tbl,eqno}};
}
const CSS=String.raw`
*{box-sizing:border-box}html{--ink:#182e36;--accent:#28656a;--line:#d6dcd7;--muted:#4e6267;color:var(--ink);background:#faf9f5;scroll-padding:22px}
body{margin:0 auto;max-width:1260px;padding:0 3vw;display:grid;grid-template-columns:clamp(210px,23vw,300px) minmax(0,830px);gap:clamp(25px,6vw,90px);font:17px/1.72 system-ui,sans-serif}
nav{position:sticky;top:0;max-height:100vh;overflow:auto;padding:55px 20px 60px 0;border-right:1px solid var(--line);font-size:14px;line-height:1.55}
nav a{display:block;color:var(--ink);text-decoration:none;padding:5px 0;overflow-wrap:anywhere}
nav a:hover,a:focus-visible{color:var(--accent);text-decoration:underline}
nav .top{font:600 19px/1.3 Georgia,serif;padding-bottom:12px}
nav summary{font-weight:650;color:var(--accent);cursor:pointer;padding:15px 0 6px}
nav details{border-top:1px solid var(--line);margin:8px 0}
nav .d2{padding-left:12px}nav .d3,nav .d4,nav .d5{padding-left:24px}
main{min-width:0;padding:52px 0 54px;overflow-wrap:anywhere}header{border-bottom:2px solid var(--ink);padding-bottom:18px;margin-bottom:32px}
h1,h2,h3,h4,h5,h6{font-family:Georgia,serif;line-height:1.2;text-wrap:balance;break-after:avoid}
h1{font-size:clamp(32px,3.8vw,54px);margin:0}h2{font-size:31px;margin:42px 0 15px}h3{font-size:24px;margin-top:30px}
header p,small,footer,figcaption,.missing{color:var(--muted);font:14px/1.6 system-ui,sans-serif}
small{font-size:12px;font-weight:650;letter-spacing:1px;color:var(--accent)}
a{color:var(--accent);text-underline-offset:3px}
pre{padding:16px;background:#edf2ef;white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 ui-monospace,monospace}
pre.result{border-left:3px solid #b78f4e;margin-top:4px}.question p{white-space:pre-wrap;margin:0}
p,li{white-space:pre-line;orphans:3;widows:3}
blockquote{border-left:3px solid var(--accent);padding-left:18px;margin-left:10px}
figure{margin:26px 0;overflow:auto;text-align:center;break-inside:avoid}
figcaption{margin-top:12px;text-align:center}img{max-width:100%;max-height:66vh;display:block;margin:auto}
table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%;font-size:16px}th,td{border-bottom:1px solid var(--line);text-align:left;padding:8px 12px}th{border-top:2px solid var(--accent)}
.math svg{max-width:100%;vertical-align:middle}.display .math svg{height:auto}.display{font-size:1.08em}
footer{margin-top:55px;border-top:1px solid var(--line);padding-top:17px}
:target:not(main){background:#e5f1eb}hr{border:none;border-top:1px solid var(--line)}
@media(max-width:820px){body{display:block;padding:0 5vw}nav{position:static;border:0;border-bottom:1px solid var(--line);max-height:38vh;padding:14px 0}main{padding-top:28px}}
@page{size:A4;margin:18mm}
@media print{html{background:white}body{display:block;max-width:none;padding:0;font:11pt/1.52 Georgia,serif}nav,footer{display:none}main{padding:0}h1{font-size:26pt}h2{font-size:18pt;margin:18pt 0 6pt}h3{font-size:14pt}header{margin-bottom:14pt;padding-bottom:8pt}figure{overflow:visible;margin:12pt 0}pre,td,th,figcaption{font-size:9pt}pre,table{break-inside:avoid}img{max-height:136mm}:target:not(main){background:transparent}}
`;
