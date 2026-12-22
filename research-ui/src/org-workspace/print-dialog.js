/** Shared preview. Its document is produced only by this module's paired, inert exporter. */
import {plan,printHTML,preparePictures} from './export.js';
import {box as defaultDialog,check,el,field,input,row} from './dialogs.js';

export async function showExport(host){
  const {name,path,text,dirty,resolvePath,image,same,download,print,dialog:box=defaultDialog}=host;
  const model=plan(text,path,resolvePath);
  const title=input(model.title||name.replace(/\.org$/i,''),'Reading copy',200);
  const q=box('Export HTML or PDF',name+(dirty?' · Includes unsaved edits.':' · Current editor text.')+
    ' Review the copy before sharing. Source blocks are never run.');
  q.root.style.width='min(1080px,94vw)';
  const settings=el('div');
  const [code,codeField]=check('Show source code',false);
  const [questions,questionField]=check('Include AI questions',false);
  const [tasks,tasksField]=check('Show task states and planning dates',true);
  const [numbered,numberField]=check('Number sections',true);
  const [author,authorField]=check('Include author',false);
  settings.append(field('Document title',title),row(numberField,tasksField,codeField,...(model.questions?[questionField]:[]),...(model.metadata.author?[authorField]:[])));
  const figures=[];
  if(model.files.length){
    const assets=el('details');assets.append(el('summary','Local figures · select files to include'));
    for(const path of model.files){const [node,field]=check(path);figures.push([path,node]);assets.append(field);}
    settings.append(assets);
  }
  const viewer=el('div'),notes=el('div');
  let ready,frame,rev=0;
  const verify=()=>{
    if(!same())throw Error('The editor changed. Close this window and export again.');
  };
  const requirePreview=()=>{
    verify();
    if(!ready||!frame?.isConnected)throw Error('Preview the current options first.');
  };
  const html=q.action('Download HTML',()=>{
    requirePreview();
    download(name.replace(/\.org$/i,'')+'.html',ready.html,q.root);
    q.say('HTML requested. The file includes the checked figures and needs no server.');
  },true);
  const pdf=q.action('Print / Save PDF',()=>{
    requirePreview();
    q.say('Choose Save as PDF in the print dialog. Disable browser headers and footers to omit the address.');
    print(frame);
  });
  const invalidate=()=>{
    rev++;ready=null;html.disabled=pdf.disabled=true;viewer.replaceChildren();notes.replaceChildren();
    q.say('Choose Preview to check this edition before downloading or printing.');
  };
  const prepare=async()=>{
    invalidate();verify();
    const seq=rev;
    if(!title.value.trim())throw Error('Give the document a title.');
    const paths=figures.filter(([,node])=>node.checked).map(([path])=>path);
    if(paths.length+model.embedded>24)throw Error('Select up to 24 figures per edition.');
    const images=new Map();let total=0;
    for(const path of paths){
      q.say('Preparing '+path);
      const data=await image(path);
      if(!q.root.open||seq!==rev)return;
      if((total+=data.length)>30000000)throw Error('Choose fewer or smaller figures.');
      images.set(path,data);
    }
    if(model.embedded){
      q.say('Preparing embedded figures…');
      await preparePictures(model);
      if(!q.root.open||seq!==rev)return;
    }
    verify();
    const result=printHTML(model,{title:title.value.trim(),code:code.checked,questions:questions.checked,tasks:tasks.checked,author:author.checked,images,numbered:numbered.checked});
    const f=el('iframe');f.title='Org print preview';
    f.style.cssText='display:block;width:100%;height:44vh;border:1px solid #d6dcd7;background:white';
    f.sandbox='allow-same-origin allow-modals';f.referrerPolicy='no-referrer';
    const loaded=new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('Preview took too long. Use a smaller document.')),12000);
      f.onload=()=>{clearTimeout(timer);resolve();};
    });
    f.srcdoc=result.html;viewer.replaceChildren(f);
    await loaded;
    if(!q.root.open||seq!==rev)return;
    const doc=f.contentDocument;
    if(!doc?.querySelector('main#top'))throw Error('This browser blocked the reading copy.');
    doc.addEventListener('click',e=>{
      const a=e.target.closest('a');
      if(!a)return;
      e.preventDefault();
      const h=a.getAttribute('href');
      if(h.startsWith('#'))doc.getElementById(h.slice(1))?.scrollIntoView();
      else q.say('Web links open only from the downloaded copy.');
    });
    await Promise.all(Array.from(doc.images,i=>i.decode()));
    await doc.fonts.ready;
    if(!q.root.open||seq!==rev)return;
    verify();frame=f;ready=result;
    html.disabled=pdf.disabled=false;
    if(result.notes.length){
      const warn=el('details');warn.append(el('summary','Review export notes'));
      for(const msg of result.notes.slice(0,20))warn.append(el('p',msg));
      notes.append(warn);
    }
    q.say('Ready · '+(model.embedded?model.embedded+' embedded, ':'')+images.size+' of '+model.files.length+' local figure files included. Check the text for private details before sharing.');
  };
  const preview=q.action('Preview',prepare);
  settings.oninput=invalidate;
  q.body.append(settings,row(preview,html,pdf),notes,viewer);invalidate();
  await q.run(prepare);
  return q;
}
