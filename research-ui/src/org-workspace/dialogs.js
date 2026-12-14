// Optional browser controls. Hosts own persistence, paths, browser transfers and editor writes.
import {day,localTime,capture,parseEntry,snippet,templates,agendaRows,included,compare,entryTime} from './tools.js';
export {el,button,row,input,field,box,note,check};

const note=x=>x instanceof Error?x.message:'Action unavailable.';

function el(tag,text='',cls=''){
  const node=document.createElement(tag);node.textContent=text;if(cls)node.className=cls;return node;
}
function button(label,fn,cls=''){
  const b=el('button',label,cls);b.type='button';b.onclick=fn;return b;
}
function row(...elements){const r=el('div','','wb-row');r.append(...elements);return r;}
function input(value='',placeholder='',max=192){
  const n=el('input');n.value=value;n.maxLength=max;n.placeholder=placeholder;return n;
}
function field(name,n){
  const wrap=el('label');wrap.append(el('span',name),n);n.setAttribute('aria-label',name);return wrap;
}
function choices(items){
  const sel=el('select');for(const [k,v] of items)sel.add(new Option(v,k));return sel;
}
function check(name,enabled=false){const n=el('input');n.type='checkbox';n.checked=enabled;return [n,field(name,n)];}
function preview(){
  const p=el('pre');p.tabIndex=0;return p;
}

let toastTimer;
export function notice(text){
  let n=document.getElementById('wb-org-notice');
  if(!n){n=el('div');n.id='wb-org-notice';n.setAttribute('role','status');
    n.style.cssText='position:fixed;bottom:22px;right:24px;z-index:100001;background:#182e36;color:#fff;box-shadow:0 6px 22px #192e3630;font:14px/1.5 system-ui;padding:12px 18px;max-width:min(410px,82vw);white-space:pre-wrap;border-radius:6px;overflow-wrap:anywhere';
    document.body.append(n);}
  n.textContent=text;window.clearTimeout(toastTimer);toastTimer=setTimeout(()=>n.remove(),6200);
}
function box(title,subtitle='',extraClass=''){
  const root=el('dialog','','wb-org-dialog');
  if(extraClass)root.classList.add(extraClass);
  if(!document.getElementById('wb-org-dialog-skin')){
    const style=el('style',STYLE);style.id='wb-org-dialog-skin';document.head.append(style);
  }
  root.setAttribute('aria-label',title);
  const pending=()=>root.querySelector('[data-filled]')&&!window.confirm('Discard this unfinished capture?');
  const protect=e=>{if(root.querySelector('[data-filled]')){e.preventDefault();e.returnValue='';}};
  window.addEventListener('beforeunload',protect);
  root.addEventListener('cancel',e=>{if(pending())e.preventDefault();});
  const titleBar=row(el('h2',title),button('Close',()=>{if(!pending())root.close();}));
  titleBar.classList.add('wb-head');
  const body=el('div','','wb-org-body');
  const status=el('div','','wb-org-msg');status.setAttribute('role','status');
  root.append(titleBar);if(subtitle)root.append(el('p',subtitle));root.append(body,status);
  document.body.append(root);root.showModal();
  const cleanup=[()=>window.removeEventListener('beforeunload',protect)];
  root.addEventListener('close',()=>{for(const fn of cleanup)fn();root.remove();},{once:true});
  const say=(text,bad=false)=>{status.textContent=text;status.classList.toggle('wb-error',bad);};
  let busy=false;
  async function run(fn){
    if(busy||!root.open)return;
    try{busy=true;root.setAttribute('aria-busy','true');await fn();}
    catch(error){say(note(error),true);}
    finally{busy=false;root.removeAttribute('aria-busy');}
  }
  return {root,body,say,run,cleanup,close:()=>root.close(),action:(title,fn,primary=false)=>
    button(title,()=>run(fn),primary?'wb-primary':'')};
}


export async function pasteEntry(apply,{read,dialog=box}){
    // No implicit reads, browser storage or remote validation. A denied
    // clipboard permission leaves a keyboard paste route in this tab.
    let text;
    try{text=await read();}
    catch{
      const q=dialog('Paste entry','Paste the text from Copy entry here with Ctrl+V or Command+V.');
      const input=el('textarea');
      input.rows=9;
      const use=q.action('Use this entry',()=>{
        const result=parseEntry(input.value);
        if(apply(result)!==false)q.close();
      },true);
      q.body.append(field('Copied Org entry',input),use);input.focus();return;
    }
    apply(parseEntry(text));
  }

// Confirm the generated fragment before handing it to the host's checked editor.
export function showInsert(kind,{expected,resolvePath,insert,afterInsert,dialog=box}){
    const labels={file:'File link',figure:'Figure',equation:'Equation',python:'Python source'};
    const q=dialog('Insert '+labels[kind],'The preview is Org text. No code runs and no link is opened.');
    const path=input('',kind==='figure'?'figures/curve.png':'notes.org',512);
    const title=input('',kind==='file'?'Optional link text':'Short descriptive name',160),body=el('textarea');
    body.maxLength=8000;body.rows=5;
    const link=['file','figure'].includes(kind),pre=preview();
    if(link)q.body.append(field('Relative file path',path));
    q.body.append(field(kind==='file'?'Link text':kind==='figure'?'Caption':'Name',title));
    if(!link){body.placeholder=kind==='python'?'# Python source':'y = a x + b';q.body.append(field(kind==='python'?'Source':'TeX body',body));}
    const make=()=>snippet(kind,{path:path.value,title:title.value,body:body.value},expected.text,expected.path,resolvePath);
    const action=q.action('Insert at cursor',()=>{
      insert(make());q.close();
      // Closing a native modal restores its former focus. Let the host restore
      // the actual editor after that step, so Undo targets the inserted text.
      afterInsert?.();
    },true);
    const refresh=()=>{try{pre.textContent=make();action.disabled=false;}catch(e){pre.textContent=note(e);action.disabled=true;}};
    q.body.append(pre,action);q.body.oninput=refresh;refresh();(link?path:title).focus();
  }


/**
 * Open an agenda, capture or registration view. The host scopes the registry and
 * supplies current snapshots, copy/paste actions and a version-checked visit.
 * A visit requests a review. The view itself can never persist a document.
 */
export async function showOrganizer(mode,host){
    const {path,local,registry,orgPath,get,create,readOrg,visit,paste,dialog=box}=host;
    const labels={account:'this account',path:'Document path',editor:'editor',origin:'No text is taken from other sources.',
      other:'Other views contribute their saved edition.',...host.labels};
    const title={agenda:'Org Agenda',capture:'Org Capture',manage:'Agenda files'}[mode];
    const q=dialog(title,'');
    q.say('Checking '+labels.account+'…');
    try{
      const reg=await registry();
      if(!q.root.open)return;
      q.say('');
      const top=row();
      const p=choices(reg.names.map(s=>[s,s]));
      const controls=el('div'),detail=el('div');
      let view=mode,seq=0;
      const key=r=>JSON.stringify([r.profile,r.group,r.path]);
      const line=r=>r.profile+' / '+r.group+' / '+r.path;
      const available=()=>reg.data.filter(reg.available);
      const current=available().find(v=>v.path===path);
      if(current)p.value=current.profile;
      else if(reg.names.length>2)p.value=local;
      else if(available().length&&!available().some(r=>r.profile===p.value))p.value=available()[0].profile;
      let draft,chosen;
      const openView=(name,force=false)=>{
        if(!force&&q.root.hasAttribute('aria-busy'))return;
        seq++;view=name;q.say('');
        const next={agenda:'Org Agenda',capture:'Org Capture',manage:'Agenda files'}[name];
        q.root.querySelector('h2').textContent=next;
        q.root.setAttribute('aria-label',next);
        detail.oninput=null;controls.replaceChildren();detail.replaceChildren();
        top.replaceChildren(...[['agenda','Agenda'],['capture','Capture'],['manage','Files']].map(([m,label])=>{
          const b=button(label,()=>openView(m));b.setAttribute('aria-pressed',String(m===view));return b;
        }));
        if(name==='agenda')showAgenda();else if(name==='manage')manage();else write();
      };
      q.body.append(top);
      if(reg.failed)q.body.append(el('p','Profile discovery is unavailable. Only '+labels.account+'’s local group is eligible.'));
      q.body.append(controls,detail);
      function manage(){
        const group=input(current?.group||'Research','Agenda name',80);
        const file=input(path||'','folder/notes.org',1024);
        const checkGroup=()=>{const v=group.value.trim();if(!v||/[\0-\x1f]/.test(v))throw Error('Name this agenda.');return v;};
        const add=async dest=>{
          const group=checkGroup(),profile=p.value;
          const name=orgPath(dest);
          const r={profile,group,path:name};
          if(reg.data.some(item=>key(item)===key(r)||line(item)===line(r)))throw Error('This file is already registered here.');
          await get(name);
          if(q.root.open){
            await reg.save([...reg.data,r]);chosen=key(r);
            const resume=q.body.hasAttribute('data-filled');
            openView(resume?'capture':'manage',true);
            q.say('Registered '+line(r)+(resume?' · Check the destination, then save the entry.':''));
          }
        };
        if(q.body.hasAttribute('data-filled'))controls.append(el('p','Draft kept here. Register a file to return to Capture, or choose Capture above.'));
        controls.append(el('p','Register one existing .org file at a time. Paths and list names stay in this browser for this account. No file is moved or shared.'),
          row(field('Session Profile',p),field('Agenda name',group)),field(labels.path,file),
          row(q.action('Register file',()=>add(file.value.trim()),true),
            q.action('New inbox in root',async()=>{
              checkGroup();
              if(reg.data.length>=32)throw Error('Remove a registration first.');
              const path=await create('');file.value=path;
              await add(path);
            })));
        detail.append(el('h3','Registered files'));
        if(!reg.data.length)detail.append(el('p','Choose the current Org file or create a new inbox.'));
        for(const entry of reg.data){
          const lineText=el('div',line(entry)+(reg.available(entry)?'':' · unavailable'));
          detail.append(row(lineText,q.action('Unregister',async()=>{
            await reg.save(reg.data.filter(r=>r!==entry));if(chosen===key(entry))chosen='';openView('manage',true);q.say('Registration removed. The file is unchanged.');
          })));
        }
      }
      function write(){
        const list=available();
        if(path&&!list.some(r=>r.path===path))list.unshift({profile:local,group:'Active editor',path});

        const dest=choices(list.map(r=>[key(r),line(r)]));
        const first=list.find(r=>r.path===path);
        if(chosen===undefined)chosen=first?key(first):list.length===1?key(list[0]):'';
        const matches=list.filter(r=>key(r)===chosen);
        if(matches.length!==1)chosen='';
        if(!chosen)dest.add(new Option('Choose an agenda file',''),0);
        dest.value=chosen?key(matches[0]):'';
        if(!draft){
          const created=new Date();
          draft={created,kind:'task',title:'',body:'',tags:'',date:day(created),time:localTime(created),scheduled:true};
        }
        const kind=choices(Object.entries(templates)),subject=input(draft.title,'What needs attention?',200);
        const date=input(draft.date),time=input(draft.time),tags=input(draft.tags,'Optional tags',120);
        const body=el('textarea');body.maxLength=8000;body.rows=3;body.value=draft.body;
        date.type='date';time.type='time';kind.value=draft.kind;
        const pre=preview();
        const [scheduled,toggle]=check('Schedule',draft.scheduled);
        const required=()=>['deadline','event'].includes(kind.value);
        const build=()=>capture({kind:kind.value,title:subject.value,date:scheduled.checked?date.value:'',
          time:scheduled.checked?time.value:'',tags:tags.value,body:body.value},draft.created);
        const go=q.action('Review and save…',async()=>{
          const i=dest.value,entry=build(),file=list.find(r=>key(r)===i);
          if(!file)throw Error('Choose a destination first.');
          const basis=await readOrg(file.path);
          const valid=()=>q.root.open&&dest.isConnected&&dest.value===i&&pre.textContent===entry;
          if(!valid())throw Error('The capture changed. Review it again.');
          go.disabled=true;
          try{await visit({path:basis.path,version:basis.version,addition:entry},q,valid);}
          finally{refresh();}
        },true);
        const copy=q.action('Copy entry',async()=>{await host.copy(build());q.say('Copied. Paste into your chosen Org file.');});
        const pasteButton=q.action('Paste entry',()=>paste(({entry,raw})=>{
          if(!q.root.open||!subject.isConnected)throw Error('Open the capture form again.');
          if(q.body.hasAttribute('data-filled')&&pre.textContent!==raw&&
             !window.confirm('Replace this unfinished draft with the copied entry?'))return false;
          draft=entry;openView('capture',true);
          q.say('Pasted into this draft. Check the destination before saving.');
        }));
        const prompt=el('div','','wb-draft-status');
        const refresh=()=>{
          chosen=dest.value;
          if(required())scheduled.checked=true;
          scheduled.disabled=required();
          date.disabled=time.disabled=!scheduled.checked;
          Object.assign(draft,{kind:kind.value,title:subject.value,date:date.value,time:time.value,tags:tags.value,
            body:body.value,scheduled:scheduled.checked});
          q.body.toggleAttribute('data-filled',!!subject.value||!!body.value||!!tags.value);
          try{pre.textContent=build();go.disabled=!dest.value;copy.disabled=false;}
          catch(e){pre.textContent=subject.value.trim()?note(e):'Enter a title to preview the Org entry.';go.disabled=copy.disabled=true;}
          prompt.textContent=!dest.value?'Choose a file. Your draft stays here while you use Files.':
            'Draft · Check the entry, then choose Review and save…';
        };
        kind.onchange=()=>{
          scheduled.checked=!['note','reading'].includes(kind.value);
          if(scheduled.checked&&!date.value)date.value=day();
          refresh();
        };
        date.onchange=()=>{if(!date.value&&!required()){time.value='';scheduled.checked=false;}refresh();};
        scheduled.onchange=()=>{if(scheduled.checked&&!date.value)date.value=day();refresh();};
        const now=button('Now',()=>{
          const local=new Date();
          date.value=day(local);time.value=localTime(local);scheduled.checked=true;refresh();
        });
        const choose=button(list.length?'Change files':'Choose or create a file',()=>openView('manage'));
        controls.append(el('p','Only this entry goes to the chosen '+labels.editor+'. '+labels.origin));
        const when=el('div','','wb-capture-when'),clock=el('div','','wb-clock-action');
        clock.append(field('Time',time),now);
        when.append(toggle,field('Date',date),clock,field('Tags',tags));
        const destination=row(...(list.length?[field('Destination',dest)]:[]),choose);
        destination.classList.add('wb-capture-destination');
        detail.append(destination,
          row(field('Template',kind),field('Title',subject)),when,
          field('Details',body),pre);
        const actions=el('div','','wb-capture-actions');
        actions.append(prompt,row(go,copy,pasteButton));detail.append(actions);
        detail.oninput=refresh;dest.onchange=refresh;refresh();subject.focus();
      }
      function showAgenda(){
        const global='All registered Profiles';
        const scope=choices([...reg.names.map(n=>[n,n]),['','Global · '+global]]);
        scope.value=!current&&reg.names.length>2&&p.value===local&&!available().some(r=>r.profile===local)?'':p.value;
        const groups=choices([]),range=choices([['week','Next 7 days'],['day','Today'],['tasks','Open tasks'],['all','All entries']]);
        const groupOptions=()=>{
          const names=available().filter(r=>r.profile===scope.value).map(r=>r.group);
          groups.replaceChildren(new Option('All agendas',''),...Array.from(new Set(names)).map(n=>new Option(n,n)));
          groups.disabled=!scope.value;
        };
        const draw=async()=>{
          const gen=++seq;const period=range.value;
          detail.replaceChildren();
          const group=new Map(),fail=[];
          for(const r of available()){
            if(scope.value&&(scope.value!==r.profile||(groups.value&&groups.value!==r.group)))continue;
            if(!group.has(r.path))group.set(r.path,[]);
            group.get(r.path).push(r.profile+' / '+r.group);
          }
          if(!group.size){
            detail.append(el('p','No registered files here. Choose Files to add a list.'));return;
          }
          detail.append(el('p','Reading the selected Org files…'));
          if(!q.root.open||gen!==seq)return;
          const today=day();let bytes=0;
          const rows=[];
          for(const [path,names] of group){
            if(!q.root.open||gen!==seq)return;
            try{
              const s=await readOrg(path);
              if((bytes+=s.text.length)>2400000)throw Error('Choose a smaller group.');
              const page=agendaRows(s.text);
              for(const warning of page.warnings.slice(0,2))fail.push(path+' · '+warning);
              for(const item of page.rows)if(included(item,period,today))
                rows.push({...item,path,version:s.version,names,dirty:s.dirty});
            }catch(e){fail.push(path+' · '+note(e));}
          }
          if(!q.root.open||gen!==seq)return;
          detail.replaceChildren();
          rows.sort(compare);
          for(const f of fail)detail.append(el('p',f,'wb-error'));
          if(!rows.length)detail.append(el('p','No matching entries in the files read.'));
          for(const r of rows.slice(0,300)){
            const open=q.action('',async()=>{
              const current=await readOrg(r.path);
              if(r.version!==current.version)throw Error('File changed. Refresh the agenda before navigating.');
              if(q.root.open&&gen===seq)await visit({path:r.path,line:r.line,version:r.version},q);
            });
            open.className='wb-ag-entry';
            open.append(el('strong',r.title),el('span',[entryTime(r,today),r.state,...r.tags.map(t=>'#'+t)].filter(Boolean).join(' · ')),
              el('small',r.names.join(', ')+' / '+r.path+' · L'+r.line+(r.dirty?' · unsaved':'')));
            detail.append(open);
          }
          if(rows.length>300)detail.append(el('p','Showing the first 300. Narrow the date range or agenda.'));
        };
        const refresh=()=>draw().catch(e=>q.say(note(e),true));
        groupOptions();
        scope.onchange=()=>{if(scope.value)p.value=scope.value;groupOptions();refresh();};
        range.onchange=groups.onchange=refresh;
        controls.append(el('p','Global combines registered files available to this account. '+labels.other),
          row(field('Session Profile',scope),field('Agenda',groups),field('Show',range)),button('Refresh agenda',refresh));
        refresh();
      }
      openView(mode);
    }catch(e){q.say(note(e),true);}
    return q;
}

const STYLE=String.raw`
.wb-org-dialog{width:min(730px,93vw);max-height:85dvh;overflow-y:auto;box-sizing:border-box;font:14px/1.5 system-ui;color:#182e36;background:#faf9f5;padding:0 22px 18px;border:1px solid #d6dcd7;border-radius:12px;box-shadow:0 16px 70px #16263342;overflow-wrap:anywhere}
.wb-org-dialog::backdrop{background:#112d3759}
.wb-org-dialog :is(h2,h3){font-family:Georgia,serif;color:#182e36;font-weight:600;line-height:1.25}
.wb-org-dialog h2{margin:0;font-size:23px}
.wb-org-dialog .wb-head{padding:14px 0;border-bottom:1px solid #d6dcd7;justify-content:space-between;position:sticky;top:0;background:#faf9f5;z-index:1}
.wb-org-dialog .wb-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0}
.wb-org-dialog label{display:flex;align-items:flex-start;gap:3px;flex-direction:column;flex:auto;min-width:100px;margin:6px 0;font-weight:500;max-width:100%}
.wb-org-dialog label:has(input[type=checkbox]){flex-direction:row-reverse;align-items:center;justify-content:flex-end;flex:0 0 auto;min-width:0}
.wb-org-dialog :is(input,textarea,select,button){border:1px solid #acbfbc;min-width:0;border-radius:5px;color:#182e36;background:white;box-sizing:border-box;padding:8px;font:inherit;width:100%}
.wb-org-dialog :is(input[type=checkbox],button){width:auto;cursor:pointer}
.wb-org-dialog button:enabled:hover{border-color:#28656a;background:#e6f2ee;color:#182e36}
.wb-org-dialog :is(.wb-primary,button[aria-pressed=true]){background:#28656a;color:white}
.wb-org-dialog :is(button,input,select,textarea):focus-visible{outline:2px solid #28656a;outline-offset:2px}
.wb-org-dialog button:disabled{opacity:.55;cursor:default}
.wb-org-dialog pre{max-height:30vh;overflow:auto;white-space:pre-wrap;background:#eff3ef;border-radius:6px;color:#182e36;font:13px/1.6 monospace;padding:12px}
.wb-org-dialog .wb-capture-destination{align-items:flex-end}
.wb-org-dialog .wb-capture-destination button{margin-bottom:6px;height:40px}
.wb-org-dialog .wb-capture-destination select{height:40px}
.wb-org-dialog .wb-capture-when{display:grid;grid-template-columns:auto minmax(142px,1fr) minmax(190px,1.3fr) minmax(115px,1fr);column-gap:10px;align-items:end;margin:8px 0}
.wb-org-dialog .wb-capture-when label{margin:0;min-width:0}
.wb-org-dialog .wb-capture-when label:has(input[type=checkbox]){min-height:40px}
.wb-org-dialog .wb-capture-when input:not([type=checkbox]),.wb-org-dialog .wb-clock-action button{height:40px;margin:0}
.wb-org-dialog .wb-clock-action{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:end;gap:6px;min-width:0}
.wb-org-dialog .wb-clock-action button{padding-inline:11px}
@media(max-width:680px){
  .wb-org-dialog .wb-capture-when{grid-template-columns:minmax(0,1fr) minmax(0,1fr);row-gap:8px}
  .wb-org-dialog .wb-capture-when .wb-clock-action{grid-column:1 / -1}
  .wb-org-dialog .wb-capture-when label:last-child{grid-column:1 / -1}
}
@media(max-width:400px){
  .wb-org-dialog{padding:0 12px 12px}
  .wb-org-dialog .wb-capture-when{grid-template-columns:auto minmax(140px,1fr)}
  .wb-org-dialog .wb-capture-actions button{padding:6px 8px}
}
.wb-org-dialog .wb-capture-actions{position:sticky;bottom:0;background:#faf9f5;padding:8px 0 4px;border-top:1px solid #d6dcd7}
@media(max-width:680px),(max-height:680px){.wb-org-dialog .wb-capture-actions{position:static}}
.wb-org-dialog .wb-draft-status{color:#405c63;font-size:13px}
.wb-org-dialog .wb-org-msg:empty{display:none}
.wb-org-dialog img{display:block;max-width:100%;margin:auto}
.wb-org-dialog .wb-org-msg{position:sticky;bottom:0;background:#faf9f5;color:#28656a;padding:6px 0}
.wb-org-dialog .wb-error{color:#953d29}
.wb-org-dialog button.wb-ag-entry{width:100%;text-align:left;display:grid;grid-template-columns:1fr auto;align-items:baseline;padding:12px 14px;gap:3px 16px;margin:7px 0}
.wb-org-dialog .wb-ag-entry small{grid-column:1/-1}
@media(max-width:670px){.wb-org-dialog button.wb-ag-entry{grid-template-columns:minmax(0,1fr)}}
.wb-org-dialog .wb-ag-entry strong{font:600 17px Georgia,serif}
.wb-org-dialog .wb-ag-entry span{color:#28656a}
.wb-org-dialog .wb-ag-entry small{color:#4e6267;font-size:12px}
`;
