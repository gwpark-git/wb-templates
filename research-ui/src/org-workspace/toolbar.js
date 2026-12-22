// Optional view. No storage, network, command registry or host capabilities are acquired here.
import {el,button,field,input,row,box} from './dialogs.js';
import {researchTemplates,plotExample,templatePlan,treeAt} from './authoring.js';
import {day,localTime} from './tools.js';

export function pickList(entries,current){
  const node=el('select');
  for(const [key,label] of Object.entries(entries))node.add(new Option(label,key));
  if(Object.hasOwn(entries,current))node.value=current;
  return node;
}
export function researchBar(invoke,allowSend=false,allowBlocks=false,allowFolding=false){
  const root=el('div','','wb-research-bar');
  root.setAttribute('role','group');root.setAttribute('aria-label','Org research tools');
  const group=(...items)=>{const g=el('div','','wb-bar-group');g.append(...items);root.append(g);};
  const action=(key,title,help)=>{
    const node=button(title,()=>invoke(key));node.title=help;node.dataset.wbAction=key;return node;
  };
  const dropdown=(title,choices)=>{
    const node=pickList({'':title,...choices},'');
    node.setAttribute('aria-label',title);node.title=title;node.options[0].disabled=true;
    node.onchange=()=>{const key=node.value;node.value='';if(key)invoke(key);};
    return node;
  };
  const brand=el('strong','wb-org'),state=action('save','Saved','Save this Org file with Jupyter');
  state.classList.add('wb-bar-state');
  const run=action('run','Run','Inspect this Python block and choose whether to run it');
  const ask=action('ask','Ask AI','Select a passage in the editor or ask a question without a selection');
  const send=action('send','Send to AI','Send this selection now as the request. No extra question or confirmation.');
  send.hidden=true;
  const review=action('review','Review','Review pending or completed requests and results');
  const active=el('span','','wb-bar-progress');active.setAttribute('role','status');
  group(brand,state,action('undo','↶','Undo'),action('redo','↷','Redo'));
  const insert=dropdown('Insert',{head:'Heading',templates:'Templates…',file:'File link',figure:'Figure',equation:'Equation',table:'Table',quote:'Quote',metadata:'Metadata',todo:'Scheduled task'});
  const tools=dropdown('Tools',{manual:'Python with review…',capture:'Capture',paste:'Paste entry',agenda:'Org Agenda',manage:'Agenda files',export:'HTML or PDF',kernel:'Python session',keys:'Org shortcuts'});
  const py=action('py','Python',allowBlocks?'Insert Python at point · <py Tab':'Insert a named Python block');
  const hint=el('span','C-c C-c','wb-block-hint');
  if(allowBlocks){
    root.classList.add('wb-has-blocks');
    group(action('ai','AI block','Write an AI request here · <ai Tab'),py,action('plot','Plot','Insert an editable Python figure · <plot Tab'),run,hint);
    group(...(allowSend?[send]:[]),ask,review,active);
    group(insert);
  }else{
    tools.options[1].remove();insert.options[1].remove();insert.options[1].remove();
    group(action('head','Heading','Add a heading in the current tree'),
      action('templates','Templates','Prepare metadata, headings, questions and blocks'),insert);
    group(py,run,...(allowSend?[send]:[]),ask,review,active);
  }
  const view=dropdown('View',{open:'Toggle viewer',edit:'Editor only',side:'Side by side',stack:'Stacked',view:'Viewer only',refresh:'Refresh view',global:'Cycle outline','fold-code':'Fold code','show-code':'Show code'});
  if(!allowFolding)for(const option of [...view.options])if(option.value.endsWith('-code'))option.remove();
  group(action('link','Comment','Review a linked Org comment at the current passage'),
    view,tools,action('help','?','Org research help'));
  return {root,update({dirty,status='',busy=false,selection=false,sending=false,block='',viewer=false}){
    send.hidden=!selection;send.disabled=!selection||sending;
    if(allowBlocks){
      run.textContent=block==='ai'?'Send block':'Run';
      run.title=block==='ai'?'Send this AI block and insert its answer · C-c C-c':block?'Run the Python block at point and insert its results · C-c C-c':'Place the cursor in an AI or Python block';
      hint.hidden=!block||selection||viewer;
      run.hidden=selection||viewer;
      for(const k of ['ai','py','plot'])root.querySelector('[data-wb-action='+k+']').hidden=viewer;
    }
    if(selection!==(ask.dataset.selection==='true')){
      ask.dataset.selection=String(selection);
      ask.textContent=selection?(allowSend?'Preview…':'Ask AI · selection'):'Ask AI';
      ask.title=selection?'Preview this selection and a question. Nothing is sent yet.':'Select a passage in the editor or ask a question without a selection';
    }
    state.textContent=dirty?'Save':'Saved';state.disabled=!dirty;state.classList.toggle('wb-dirty',dirty);
    active.textContent=status;active.hidden=!status;review.classList.toggle('wb-has-results',!!status);
    run.disabled=allowBlocks?(!block||(block==='ai'?sending:busy)):busy;
  }};
}

export function prepareTemplate({text,offset,name,author='',selection='',kind='child',apply}){
  const t=treeAt(text,offset);
  const q=box('Org templates',(t.heading?'Under '+t.heading.title:'At document level')+' · L'+t.line+
    ' · One editor change. No execution or message.','wb-research-dialog');
  const choose=pickList(researchTemplates,kind),title=input('', 'Heading or caption',160),by=input(author,'Optional author',160);
  const key=input('','Automatic unique name',62),lang=input('text','Language',31);
  const date=input(day(new Date())),time=input(localTime(new Date()));date.type='date';time.type='time';
  const content=el('textarea');content.rows=6;content.maxLength=64000;content.spellcheck=false;
  const preview=el('pre');preview.tabIndex=0;
  const titleField=field('Title',title),byField=field('Author',by),keyField=field('Name',key),langField=field('Language',lang);
  const dateField=field('Date',date),timeField=field('Time',time),bodyField=field('Body',content);
  const data=()=>({kind:choose.value,title:title.value,author:by.value,body:content.value,name:key.value,language:lang.value,date:date.value,time:time.value});
  let plan;
  function show(){
    try{
      plan=templatePlan(text,offset,data());preview.textContent=plan.insert.trim();
      commit.disabled=false;q.say('Insert near line '+text.slice(0,plan.from).split('\n').length+'. Selected text stays in place.');
    }catch(error){plan=undefined;commit.disabled=true;preview.textContent='';q.say(error.message,true);}
  }
  const drafts=new Map();
  let last;
  function update(){
    if(last)drafts.set(last,{title:title.value,content:content.value});
    const k=choose.value,block=['python','plot','source'].includes(k);
    const draft=drafts.get(k);
    titleField.hidden=block||k==='quote';byField.hidden=k!=='metadata';
    keyField.hidden=!block&&k!=='table';langField.hidden=k!=='source';
    dateField.hidden=k!=='todo'&&k!=='metadata';timeField.hidden=k!=='todo';
    bodyField.hidden=!block&&k!=='question'&&k!=='quote';
    title.value=draft?.title??(k==='metadata'?t.doc.title||name.replace(/\.org$/i,'').replace(/_/g,' '):'');
    content.value=draft?.content??(k==='plot'?plotExample:k==='python'?'values = [1, 2, 3]\nprint(sum(values))':
      ['question','quote'].includes(k)?selection.slice(0,64000):'');
    if(k==='metadata'){
      const recorded=key=>[t.doc.preamble,...t.doc.headings.map(h=>h.blocks)].flat().some(b=>b.kind==='keyword'&&b.raw.toLowerCase().trimStart().startsWith('#+'+key+':'));
      titleField.hidden=recorded('title');byField.hidden=recorded('author');dateField.hidden=recorded('date');
    }
    last=k;show();
  }
  const commit=q.action('Insert template',async()=>{if(plan){await apply(plan);q.close();}},true);
  q.body.append(row(field('Template',choose),titleField,keyField,langField),row(byField,dateField,timeField),bodyField,
    row(el('strong','Org source'),commit),preview);
  q.body.oninput=e=>{if(e.target!==choose)show();};choose.onchange=update;update();
  if(!titleField.hidden)title.focus();else if(!bodyField.hidden)content.focus();
  return q;
}

export const barSkin=''+
'.wb-research-bar,.wb-research-bar *{box-sizing:border-box}'+
'.wb-research-bar{display:flex;align-items:center;gap:6px;max-width:100%;overflow-x:auto;padding:5px 8px;scrollbar-width:thin;'+
'background:var(--jp-layout-color1,#fff);border-bottom:1px solid var(--jp-border-color2,#d3dfdc);color:var(--jp-ui-font-color1,#183934);'+
'font:13px/1.35 var(--jp-ui-font-family,system-ui);white-space:nowrap}'+
'.wb-research-bar .wb-bar-group{display:flex;align-items:center;gap:3px;flex-shrink:0}'+
'.wb-research-bar .wb-bar-group+.wb-bar-group{border-left:1px solid var(--jp-border-color2,#d3dfdc);padding-left:6px}'+
'.wb-research-bar strong{letter-spacing:.01em}.wb-bar-state,.wb-bar-progress{font-size:11px;margin:0 4px;color:var(--jp-ui-font-color2,#46645d)}'+
'.wb-research-bar button,.wb-research-bar select{font:inherit;color:inherit;cursor:pointer;background:transparent;height:28px;'+
'border:1px solid transparent;border-radius:4px;padding:2px 6px;min-width:26px}'+
'.wb-research-bar select{max-width:76px;padding:2px;background-color:var(--jp-layout-color1,#fff)}'+
'.wb-research-bar button:hover,.wb-research-bar select:hover,.wb-research-bar .wb-has-results{background:var(--jp-layout-color2,#e3f0ed);border-color:#82b5ab}'+
'.wb-research-bar button:focus-visible,.wb-research-bar select:focus-visible{outline:2px solid #289e93}'+
'.wb-research-bar [hidden]{display:none!important}'+
'.wb-research-bar:not(.wb-has-blocks) button[data-wb-action=ask]:not([data-selection=true]),.wb-research-bar button[data-wb-action=send],.wb-research-bar.wb-has-blocks button[data-wb-action=run]{background:#086b61;color:white;font-weight:600}'+
'.wb-research-bar.wb-has-blocks{flex-wrap:wrap;gap:3px 6px;padding:4px 7px}'+
'.wb-research-bar.wb-has-blocks [data-wb-action=ai],.wb-research-bar.wb-has-blocks [data-wb-action=py],.wb-research-bar.wb-has-blocks [data-wb-action=plot]{font-weight:550}'+
'.wb-research-bar .wb-block-hint{margin:0 3px;color:var(--jp-ui-font-color2,#58706e);font:11px var(--jp-code-font-family,monospace)}'+
'@media(max-width:1050px){.wb-research-bar .wb-block-hint{display:none}}'+
'.wb-research-bar.wb-has-blocks .wb-bar-group{flex-wrap:wrap;max-width:100%}'+
'.wb-research-bar button[data-wb-action=send]:enabled:hover{background:#054e46}'+
'.wb-research-bar button[data-wb-action=run]{border-color:#438f84}'+
'.wb-research-bar button:disabled{opacity:.5;cursor:default}.wb-bar-progress,.wb-bar-state.wb-dirty{font-weight:bold}'+
'.wb-research-dialog [hidden]{display:none!important}.wb-org-dialog.wb-question-dialog{max-height:92dvh}'+
'.wb-org-dialog.wb-question-dialog .wb-org-msg{position:static}'+
'.wb-question-dialog .wb-org-body>small{display:block;margin-bottom:4px}'+
'.wb-question-dialog .wb-org-body pre{margin:4px 0 8px;line-height:1.45}'+
'.wb-question-dialog .wb-org-body .wb-row{align-items:flex-end}'+
'.wb-question-dialog .wb-row button.wb-primary{margin-bottom:6px}'+
'.wb-research-dialog pre{max-height:34vh;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}'+
'.wb-research-dialog textarea{display:block;width:100%;font:13px/1.45 var(--jp-code-font-family,monospace)}'+
'.wb-research-dialog img{max-width:100%;max-height:46vh;object-fit:contain}.wb-research-dialog details{margin:8px 0}'+
'.wb-research-dialog summary{cursor:pointer;color:#166654;font-weight:600}.wb-research-dialog .wb-row{align-items:end}'+
'.wb-research-dialog small{color:#516863;white-space:pre-line;overflow-wrap:anywhere}'+
'@media(max-width:900px){.wb-research-bar{flex-wrap:wrap;gap:3px}.wb-research-bar .wb-bar-group{padding-left:1px!important;border:0!important}.wb-research-bar button{padding:1px 4px}}';
