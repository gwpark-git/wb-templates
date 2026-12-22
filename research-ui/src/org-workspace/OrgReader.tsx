import React, {useEffect, useMemo, useRef, useState} from 'react';
import {OrgToolFrame, atPassage, type ReferenceDraft, type CommentMode} from '../index';
import {evidence, encodeNotes, maxBytes, mergeNotes, position, quotation, questionRange, lineOffset, type Note, type Snapshot} from './notes';

import {managedFigure,parseOrg} from '../org';
import {hasPictureSyntax,orgPictures} from './pictures';
import type {LinkedNote} from './research.js';
import {agendaRows, entryTime, included, localDay} from './agenda';
export {evidence, encodeNotes, mergeNotes, quotation, type Snapshot, type Note} from './notes';
export {agendaRows, entryTime, included, compare} from './agenda';

export interface ReaderCommand {jump?:number; version?:string; action?:string; layout?:string}
/** The embedding editor supplies immutable snapshots, navigation and explicit external actions. */
export type ReaderQuestion={from:number;to:number} & (
  {kind:'passage'} | {kind:'draft'|'note';body:string} |
  {kind:'linked';body:string;revision:string;key:string;index:number}
);
export interface OrgReaderHost {
  ask?:(snap:Snapshot,target:ReaderQuestion)=>Promise<void>;
  /** Immediate submission is opt-in. A host that only previews cannot send. */
  send?:(snap:Snapshot,target:ReaderQuestion)=>Promise<void>;
  editorName?:string;
  foldCode?:boolean;
  checkVisible?:(from:number,to:number)=>void;
  resolveImage?:(snap:Snapshot,raw:string)=>Promise<{url:string;label?:string}>;
  linked?:{
    read:(snap:Snapshot)=>Promise<{rows:LinkedNote[];revision:string}>;
    review:(snap:Snapshot,line:number,body?:string,toggle?:string,expected?:string)=>Promise<boolean>;
  };
  quoteLabel?:string;
  copy?:(text:string)=>Promise<void>;
  downloadNotes?:(json:string)=>void;
  readNotes?:(file:File)=>Promise<string>;
  connect:(f:(cmd:ReaderCommand)=>void)=>()=>void;
  automatic:(value:boolean)=>void;
  follow:(snap:Snapshot,raw:string)=>void;
  snapshot:()=>Promise<Snapshot>;
  same:(s:Snapshot)=>boolean;
  dirty:()=>boolean;
  listen:(f:()=>void)=>()=>void;
  hide:()=>void;
  visible:()=>boolean;
  layout:(value:string)=>void;
  delay:()=>number;
  go:(s:Snapshot,line:number)=>void;
}
const errorText=(e:unknown)=>e instanceof Error?e.message:'This action was unavailable.';

/** Version-bound view of a live editor. Keep the host object stable for one editor lifetime. */
export function OrgReader({host, initial}:{host:OrgReaderHost;initial:Snapshot}) {
  const [snap,setSnap]=useState(initial);
  const [code,setCode]=useState({closed:host.foldCode,revision:0});
  const [changed,setChanged]=useState(!host.same(initial)), [dirty,setDirty]=useState(host.dirty());
  const [automatic,auto]=useState(true);
  const [large,manualOnly]=useState(false);
  const [agenda,showAgenda]=useState(false);
  const [target,jump]=useState<{line_start:number;line_end:number}>();
  const [layout,arrange]=useState('side');
  const pending=useRef(0);
  const [status,tell]=useState('');
  const [selection,select]=useState<ReferenceDraft>();
  const [selectionReset,resetSelection]=useState(0);
  const [draft,setDraft]=useState<ReferenceDraft>();
  const [body,edit]=useState('');
  const [mode,setMode]=useState<CommentMode>('all');
  const [notes,store]=useState<Note[]>([]);
  const [linked,loadLinked]=useState<{rows:LinkedNote[];revision:string;version?:string;error?:string}>({rows:[],revision:''});
  const [saving,setSaving]=useState(false);
  const [asking,setAsking]=useState(false);
  const askError=useRef<HTMLParagraphElement>(null);
  const assets=useMemo(()=>host.resolveImage?((raw:string)=>host.resolveImage!(snap,raw)):undefined,[host,snap]);
  useEffect(()=>{
    let live=true;
    if(host.linked)host.linked.read(snap).then(value=>{if(live)loadLinked({...value,version:snap.version});})
      .catch(e=>{if(live)loadLinked({rows:[],revision:'',version:snap.version,error:errorText(e)});});
    return ()=>{live=false;};
  },[host,snap]);
  const active=linked.version===snap.version?linked.rows:[];
  const [unexported,mark]=useState(false);
  const [copy,setCopy]=useState('');
  const latest=useRef(notes);latest.current=notes;
  const input=useRef<HTMLTextAreaElement>(null),file=useRef<HTMLInputElement>(null);
  const verify=useMemo(()=>{
    let check:ReturnType<typeof evidence>|undefined;
    return (ref:ReferenceDraft)=>(check??=evidence(snap))(ref);
  },[snap]);
  const [period,range]=useState('all');
  const list=useMemo(()=>agenda?agendaRows(snap.text):{rows:[],warnings:[]},[agenda,snap]);
  const today=localDay();
  const entries=list.rows.filter(r=>included(r,period,today));
  const current=(ref:ReferenceDraft)=>ref.source_version===snap.version && ref.object_id===snap.id;
  const earlier=notes.filter(n=>!current(n.ref));
  const guard=()=>{
    if(!host.same(snap)) throw Error('The editor changed. Refresh the view before using a passage.');
  };
  React.useLayoutEffect(()=>{
    let timer:number|undefined;
    const update=()=>{
      window.clearTimeout(timer);
      const token=++pending.current;
      const different=!host.same(snap);
      setChanged(different);setDirty(host.dirty());
      if(!different){manualOnly(false);return;}
      if(!automatic||draft||selection||!host.visible())return;
      const apply=async()=>{
        if(token!==pending.current||!host.visible())return;
        try{
          const next=await host.snapshot();
          if(token!==pending.current||!host.visible()||!host.same(next))return;
          jump(undefined);setSnap(next);setChanged(false);manualOnly(false);tell('');
        }catch(e){if(token===pending.current)tell(errorText(e));}
      };
      timer=window.setTimeout(()=>{
        if(token!==pending.current||!host.visible())return;
        const ms=host.delay();
        manualOnly(ms<0);
        if(ms>350)timer=window.setTimeout(apply,ms-350);
        else if(ms>=0)void apply();
      },350);
    };
    const stop=host.listen(update);
    update();
    return ()=>{pending.current++;window.clearTimeout(timer);stop();};
  },[host,snap,automatic,draft,selection]);
  useEffect(()=>{
    if(!unexported && !body.trim()) return;
    const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue='';};
    window.addEventListener('beforeunload',warn);
    return ()=>window.removeEventListener('beforeunload',warn);
  },[unexported,body]);
  useEffect(()=>{if(draft)input.current?.focus();},[draft]);
  function pick(ref:ReferenceDraft) {
    try{guard();select(verify(ref));tell('');setCopy('');} catch(e){tell(errorText(e));}
  }
  function begin(ref:ReferenceDraft) {
    try {
      guard();verify(ref);
      if (draft && body.trim()) {input.current?.focus();throw Error('Keep or cancel your current draft first.');}
      edit('');setDraft(ref);select(ref);tell('');setCopy('');
      if (mode==='hidden') setMode('all');
    }catch(e){tell(errorText(e));}
  }
  async function ask(ref:ReferenceDraft | LinkedNote,kind:ReaderQuestion['kind']='passage',body='',index=0,direct=false) {
    const invoke=direct?host.send:host.ask;
    if(!invoke||asking||saving)return;
    try{
      guard();setAsking(true);tell('');
      let request:ReaderQuestion;
      if('key' in ref){
        if(ref.stale||!ref.passage||!linked.revision||!ref.bodies[index])
          throw Error('Refresh the linked discussion before asking.');
        const from=lineOffset(snap.text,ref.start),to=from+ref.passage.length;
        if(snap.text.slice(from,to)!==ref.passage)throw Error('The original passage changed. Refresh first.');
        request={from,to,kind:'linked',key:ref.key,index,revision:linked.revision,body:ref.bodies[index]};
      } else {
        const scope=questionRange(snap,ref);
        request=kind==='draft'||kind==='note'?{...scope,kind,body}:{...scope,kind:'passage'};
      }
      // A selection across an illustration can contain a long, invisible
      // image definition. Send that source only via an explicit preview.
      if(direct&&hasPictureSyntax(snap.text.slice(request.from,request.to))){
        const parsed=parseOrg(snap.text);
        const hidden=[...orgPictures(parsed).values()].flat().some(part=>
          request.from<lineOffset(snap.text,part.lineEnd)+parsed.lines[part.lineEnd-1].length&&
          request.to>lineOffset(snap.text,part.lineStart));
        if(hidden)throw Error('This selection includes embedded image source. Preview it before sending, or select just the text.');
      }
      host.checkVisible?.(request.from,request.to);
      await invoke.call(host,snap,request);
    }catch(e){
      tell(errorText(e));
      requestAnimationFrame(()=>askError.current?.scrollIntoView({block:'nearest'}));
    }finally{setAsking(false);}
  }
  function keep() {
    try {
      guard();
      if (!draft || !body.trim() || body.length>4096) throw Error('Enter a comment of up to 4096 characters.');
      const item={id:crypto.randomUUID(),ref:verify(draft),time:new Date().toISOString(),resolved:false,body};
      const next=[...notes,item];
      encodeNotes(next);
      store(next);mark(true);setDraft(undefined);edit('');setMode('all');
      tell(host.downloadNotes?'Comment kept in this tab. Download notes to keep a copy.':'Comment kept in this tab only.');
    } catch(e) {tell(errorText(e));}
  }
  async function link(line:number,text='',toggle='') {
    if(!host.linked||saving)return;
    try{
      guard();
      if((toggle||!text)&&draft&&body.trim())throw Error('Keep or cancel your draft first.');
      setSaving(true);
      if(!await host.linked.review(snap,line,text,toggle,linked.revision))return;
      const next=await host.snapshot();
      if(!host.same(next))throw Error('Discussion saved. Refresh the source to see the new link.');
      pending.current++;setDraft(undefined);select(undefined);edit('');setCopy('');
      setSnap(next);setChanged(false);tell('Saved discussion and verified the source link.');
    }catch(e){tell(errorText(e));}finally{setSaving(false);}
  }
  async function refresh() {
    try{
      if(draft && body.trim()) throw Error('Copy or cancel the pending draft before refreshing.');
      const token=++pending.current;
      const next=await host.snapshot();
      if(token!==pending.current)return;
      if (!host.same(next)) throw Error('The editor changed again. Refresh once more.');
      setDraft(undefined);select(undefined);setCopy('');setSnap(next);setChanged(false);
      jump(undefined);manualOnly(false);tell('Showing the current editor text.');
    }catch(e){tell(errorText(e));}
  }
  React.useLayoutEffect(()=>host.connect(cmd=>{
    if(cmd.action==='refresh')void refresh();
    else if(cmd.action==='fold-code'||cmd.action==='show-code')
      setCode(prev=>({closed:cmd.action==='fold-code',revision:prev.revision+1}));
    else if(cmd.action==='auto')auto(value=>!value);
    else if(cmd.action==='agenda')showAgenda(true);
    else if(cmd.layout){host.layout(cmd.layout);arrange(cmd.layout);}
    else if(cmd.jump){
      try{
        guard();
        if(cmd.version!==snap.version)throw Error('The target changed. Refresh the link or agenda.');
        host.go(snap,cmd.jump);jump({line_start:cmd.jump,line_end:cmd.jump});
      }catch(e){tell(errorText(e));}
    }
  }));
  React.useLayoutEffect(()=>host.automatic(automatic),[automatic,host]);
  async function copySelection(markdown:boolean) {
    try {
      guard();if(!selection)return;verify(selection);
      const text=markdown?quotation(snap,selection):selection.quote!;
      setCopy(text);
      try {if(!host.copy)throw Error();await host.copy(text);tell('Copied as plain text. Nothing was sent.');}
      catch {tell('Use the selection below to copy the text.');}
    } catch(e){tell(errorText(e));}
  }
  function download() {
    try {
      if(!host.downloadNotes)return;
      host.downloadNotes(encodeNotes(notes));
      mark(false);tell('Download requested. Check your file before closing this tab.');
    }catch(e){tell(errorText(e));}
  }
  async function restore(file:File) {
    try{
      if (file.size>maxBytes) throw Error('Choose a passage notes file within 1 MiB.');
      if(!host.readNotes)return;
      const text=await host.readNotes(file);guard();
      const next=mergeNotes(text,latest.current,verify,snap);
      store(next.notes);setMode('all');
      tell('Matching notes restored. The source is unchanged.'+
        (next.skipped?' Other documents or editions skipped · '+next.skipped+'. Keep the original file.':''));
    }catch(e){tell(errorText(e));}
  }

  const preview=host.send?'Preview…':'Ask AI';
  const composer=draft?{reference:draft,content:<section className="wb-margin-editor" onDoubleClick={e=>e.stopPropagation()}>
    <strong>Comment · {position(draft)}</strong>
    <blockquote>{draft.quote}</blockquote>
    <textarea ref={input} aria-label="Passage comment" placeholder="Write a note about this passage" rows={4} maxLength={4096}
      value={body} onChange={event=>edit(event.target.value)} onKeyDown={event=>{
        if ((event.ctrlKey||event.metaKey)&&event.key==='Enter'&&!event.nativeEvent.isComposing){event.preventDefault();keep();}
      }}/>
    {host.linked&&<button type="button" disabled={saving||changed||!body.trim()} onClick={()=>{
      const ref=verify(draft);
      if('line_start' in ref.locator&&typeof ref.locator.line_start==='number')void link(ref.locator.line_start,body);
    }}>Link &amp; save…</button>}
    <button type="button" disabled={changed || !body.trim()} onClick={keep}>Keep in this tab</button>
    {host.send&&<button type="button" className="wb-org-send" data-wb-send="draft" disabled={saving||changed||asking||!body.trim()}
      title="Send this draft with its passage now. Keep the draft here."
      onClick={e=>{if(e.detail<2)void ask(draft,'draft',body,0,true);}}>Send to AI</button>}
    {host.ask&&<button type="button" className="wb-org-ask" data-wb-ask="draft" disabled={saving||changed||asking}
      title="Use this draft as an editable question. Leave the comment here."
      onClick={()=>void ask(draft,'draft',body)}>{preview}</button>}
    <button type="button" onClick={()=>{edit('');setDraft(undefined);}}>Cancel</button>
  </section>}:undefined;
  const controls=<>
    <label>Layout<select aria-label="Org layout" value={layout} onChange={e=>{
      const value=e.target.value;
      if(value==='edit'){host.hide();return;}
      host.layout(value);arrange(value);
    }}>
      <option value="edit">Editor only</option><option value="side">Side by side</option>
      <option value="stack">Stacked</option><option value="view">Viewer only</option>
    </select></label>
    <button aria-pressed={agenda} onClick={()=>showAgenda(!agenda)}>Agenda</button>
    <label><input type="checkbox" checked={automatic} onChange={e=>auto(e.target.checked)}/>Auto refresh</label>
    <button onClick={refresh}>Refresh view</button>
    {host.downloadNotes&&<button onClick={download} disabled={!notes.length}>Download notes</button>}
    {host.readNotes&&<><input hidden ref={file} type="file" accept=".json,application/json" aria-label="Choose notes file"
      onChange={e=>{const f=e.target.files?.[0];e.target.value='';if (f)void restore(f);}}/>
    <button onClick={()=>file.current?.click()} disabled={changed}>Load notes</button></>}
    <button onClick={host.hide}>Hide</button>
  </>;
  const notices=<>
    <small>Source edits stay in {host.editorName||'the editor'}. {host.linked?'Link & save writes a companion Org file. Other comments stay in this tab':'Comments stay in this tab'}{unexported&&host.downloadNotes?' · download before closing':''}.</small>
    {linked.version===snap.version&&linked.error&&<p role="alert" className="wb-reader-alert">{linked.error}</p>}
    {active.some(r=>r.stale)&&<p role="alert" className="wb-reader-alert">A linked passage changed. Review the two files before linking new comments.</p>}
    {changed && <p className="wb-reader-alert" role="alert">Source changed. {draft?'A draft is open. Copy or cancel it first.':selection?'Clear your quotation to continue.':!automatic||large?'Use Refresh view.':'Waiting for a pause in editing…'}</p>}
    {agenda && <section className="wb-ag-preview" aria-label="File agenda">
      <strong>Current file · dates and open tasks</strong>{' '}
      <select aria-label="File agenda period" value={period} onChange={e=>range(e.target.value)}>
        <option value="all">All entries</option><option value="day">Today</option>
        <option value="week">Next 7 days</option><option value="tasks">Open tasks</option>
      </select>
      {list.warnings.slice(0,3).map((w,n)=><p key={n}>{w}</p>)}
      {!entries.length&&<p>No open tasks or simple dates.</p>}
      {entries.slice(0,100).map((r,i)=><button key={i} disabled={changed}
        onClick={()=>{try{guard();host.go(snap,r.line);jump({line_start:r.line,line_end:r.line});}catch(e){tell(errorText(e));}}}>
          <span>{entryTime(r,today)}</span> {r.state} {r.title} · L{r.line}
      </button>)}
      {entries.length>100&&<p>First 100 entries shown.</p>}
    </section>}
    {status && <p role="status" ref={askError}>{status}</p>}
    {selection && !(draft&&(host.ask||host.send)) && <div className="wb-quotation">
      <strong>{position(selection)}</strong>
      <button disabled={changed} onClick={()=>copySelection(false)}>Copy exact text</button>
      <button disabled={changed} onClick={()=>copySelection(true)}>{host.quoteLabel||'Copy Markdown quote'}</button>
      <button disabled={changed} onClick={()=>begin(selection)}>Comment here</button>
      {host.send&&<button type="button" className="wb-org-send" data-wb-send="quote" disabled={changed||saving||asking}
        title="Send the displayed selection now"
        onClick={e=>{if(e.detail<2)void ask(selection,'passage','',0,true);}}>Send to AI</button>}
      {host.ask&&<button className="wb-org-ask" data-wb-ask="quote" disabled={changed||saving||asking}
        onClick={()=>void ask(selection)}>{preview}</button>}
      <button onClick={()=>{select(undefined);setCopy('');resetSelection(n=>n+1);}}>Clear selection</button>
      <pre>{copy || selection.quote}</pre>
    </div>}
  </>;
  const footer=earlier.length>0?<details open className="wb-older-notes">
    <summary>Earlier version · review separately</summary>
    {earlier.map(n=><article key={n.id}><small>{position(n.ref)} · {n.ref.source_version.slice(0,12)}</small>
      <blockquote>{n.ref.quote}</blockquote><p>{n.body}</p></article>)}
  </details>:null;
  return <OrgToolFrame foldCode={code.closed} foldRevision={code.revision} focusLocator={changed?undefined:target} focusSourceVersion={snap.version} text={snap.text} objectId={snap.id} sourceVersion={snap.version}
    caption={<strong>{snap.name} · {changed?'earlier view':dirty?'unsaved editor':'editor'} · {snap.version.slice(0,8)}</strong>}
    commands={controls} notices={notices} footer={footer} annotationMode={mode} onModeChange={setMode}
    previewAsset={raw=>managedFigure(raw.replace(/^file:/,''))}
    resolveAsset={assets} onFollowLink={link=>host.follow(snap,link)} onSelect={pick} onAnnotate={begin} composer={composer}
    onAsk={host.ask?(ref=>void ask(ref)):undefined} selectionReset={selectionReset}
    onSend={host.send?(ref=>void ask(ref,'passage','',0,true)):undefined} sendDisabled={asking||saving||changed}
    commentsAt={range=>[
      ...active.filter(r=>r.start>=range.lineStart&&r.start<=range.lineEnd&&!(mode==='unresolved'&&r.state==='DONE'))
        .map(r=><article key={r.key} className="wb-margin-comment wb-linked-comment" onDoubleClick={e=>e.stopPropagation()}>
          <small>{r.tag} · {r.stale?'Source changed':r.state==='DONE'?'Resolved':'Open'} · L{r.start}</small>
          {mode!=='markers'&&r.bodies.map((message,i)=><div className="wb-comment-message" key={i}>
            <p>{message}</p>
            {host.send&&<button type="button" className="wb-org-send" data-wb-send="linked"
              disabled={changed||r.stale||!r.passage||saving||asking} title="Send this quoted message with its passage now"
              aria-label={'Send '+r.tag+' message '+(i+1)+' with its passage to AI'}
              onClick={e=>{if(e.detail<2)void ask(r,'linked','',i,true);}}>Send to AI</button>}
            {host.ask&&<button type="button" className="wb-org-ask" data-wb-ask="linked"
              disabled={changed||r.stale||!r.passage||saving||asking} title="Quote just this message and its passage"
              aria-label={'Ask AI about '+r.tag+' message '+(i+1)}
              onClick={()=>void ask(r,'linked','',i)}>{preview}</button>}
          </div>)}
          <button disabled={changed} onClick={()=>host.follow(snap,r.link)}>Open notes</button>
          <button disabled={changed||r.stale||saving} onClick={()=>link(r.start)}>Reply</button>
          <button disabled={changed||r.stale||saving} onClick={()=>link(r.start,'',r.key)}>{r.state==='DONE'?'Reopen':'Resolve'}</button>
        </article>),
      ...notes.filter(n=>atPassage(n.ref,snap.id,snap.version,range) && !(mode==='unresolved' && n.resolved))
      .map(n=><article key={n.id} className="wb-margin-comment" onDoubleClick={e=>e.stopPropagation()}>
        <small>{position(n.ref)} · {n.resolved?'Resolved':'Open'} · {new Date(n.time).toLocaleString()}</small>
        {mode!=='markers' && <><blockquote>{n.ref.quote}</blockquote><p>{n.body}</p></>}
        <button disabled={changed} onClick={()=>pick(n.ref)}>Quote passage</button>
        {host.send&&mode!=='markers'&&<button type="button" className="wb-org-send" data-wb-send="note"
          disabled={changed||saving||asking} title="Send this quoted comment with its passage now"
          onClick={e=>{if(e.detail<2)void ask(n.ref,'note',n.body,0,true);}}>Send to AI</button>}
        {host.ask&&mode!=='markers'&&<button type="button" className="wb-org-ask" data-wb-ask="note"
          disabled={changed||saving||asking} title="Quote just this comment and its passage"
          onClick={()=>void ask(n.ref,'note',n.body)}>{preview}</button>}
        <button disabled={changed} onClick={()=>{
          try{guard();verify(n.ref);store(notes.map(item=>item===n?{...item,resolved:!item.resolved}:item));mark(true);}
          catch(e){tell(errorText(e));}
        }}>{n.resolved?'Reopen':'Resolve'}</button>
      </article>)]}/>;
}
