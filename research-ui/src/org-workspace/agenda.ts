/** Expand open headings and written dates only. Hosts select files and supply a local day. */
import {parseOrg, type OrgHeading} from '../org';

export type Entry = {
  title:string; line:number; day:string; time:string; state:string; tags:string[];
  kind:'Event'|'Start'|'Due'|'Task'; repeat?:string;
};
export function calendarDate(day:string) {
  if(!/^\d{4}-\d\d-\d\d$/.test(day)) return false;
  const t=new Date(day+'T00:00:00Z');
  return Number.isFinite(t.getTime()) && t.toISOString().slice(0,10)===day;
}
const isPrivateTree=(h:OrgHeading)=>h.tags.some(t=>t.toUpperCase()==='ARCHIVE')||/^COMMENT(?:\s|$)/.test(h.title);
const control=/^\s*(?:CLOSED|SCHEDULED|DEADLINE):/;
const date=/<(\d{4}-\d\d-\d\d)(?:\s+[^<>\s\d.+\-:]{1,14})?(?:\s+((?:[01]?\d|2[0-3]):[0-5]\d)(?:-(?:[01]?\d|2[0-3]):[0-5]\d)?)?(?:\s+([.+-]{1,2}\d+[hdwmy](?:\/\d+[hdwmy])?))?(?:\s+--?\d+[hdwmy])?>/g;

/** Snapshot only. Never read a linked file or run a code block or diary expression. */
export function agendaRows(text:string) {
  const org=parseOrg(text);
  const completed=new Set(['DONE','CANCELLED','CANCELED']);
  const warnings=[...org.warnings];
  for(const key of org.preamble.filter(b=>b.kind==='keyword')){
    const def=key.raw.match(/^\s*#\+(?:SEQ_)?TODO:\s*(.+)$/i);
    if(!def)continue;
    const tail=def[1].includes('|')?def[1].split('|').pop()!:def[1].trim().split(/\s+/).pop()!;
    for(const word of tail.trim().split(/\s+/))if(word)completed.add(word.replace(/\(.*\)$/, ''));
  }
  const rows:Entry[]=[];
  let hidden=Infinity;
  for(const h of org.headings) {
    if(h.level<=hidden)hidden=Infinity;
    if(hidden===Infinity&&isPrivateTree(h))hidden=h.level;
    if(h.level>=hidden || completed.has(h.todo||''))continue;
    const base={title:h.title||'(Untitled)',state:h.todo||'',line:h.lineStart,tags:h.tags};
    const old=rows.length;
    const seen=new Set<string>();
    function scan(raw:string,n:number) {
      // Only a planning line immediately after the heading has planning semantics.
      const planning=n===h.lineStart+1 && control.test(raw);
      const content=raw.replace(/(?:^|\s)([~=])[^~=\n]*?\1(?=\s|$)/g,' ').replace(/\[\[[^\n]*?\]\]/g,'');
      for(const m of content.matchAll(date)) {
        if(!calendarDate(m[1])){warnings.push('Check the date on line '+n+'.'); continue;}
        const key=planning?content.slice(0,m.index).match(/(?:^|\s)(SCHEDULED|DEADLINE|CLOSED):\s*$/)?.[1]:'';
        if(key==='CLOSED')continue;
        const kind=key==='DEADLINE'?'Due':key==='SCHEDULED'?'Start':'Event';
        const time=m[2]?.replace(/^(\d):/,'0$1:')||'';
        const signature=JSON.stringify([kind,m[1],time]);
        if(seen.has(signature))continue;
        seen.add(signature);
        rows.push({...base,day:m[1],time,kind,repeat:m[3]});
      }
      if(planning && /(SCHEDULED|DEADLINE):/.test(raw) && rows.length===old)
        warnings.push('No supported planning date on line '+n+'.');
    }
    scan(h.title,h.lineStart);
    for(const block of h.blocks)if(block.kind==='paragraph'||block.kind==='list'){
      const lines=block.raw.split('\n');
      for(let i=0;i<lines.length;i++)scan(lines[i],block.lineStart+i);
    }
    if(h.todo && rows.length===old)rows.push({...base,day:'',time:'',kind:'Task'});
  }
  if(rows.some(r=>r.repeat))warnings.push('Repeating dates show only the written occurrence.');
  return {rows:rows.sort(compare),warnings};
}
export function compare(a:Entry,b:Entry) {
  return (a.day||'Z').localeCompare(b.day||'Z')||a.time.localeCompare(b.time)||a.line-b.line;
}
export function included(r:Entry,period:string,today:string) {
  if(period==='all')return true;
  if(period==='tasks')return !!r.state;
  if(!r.day)return false;
  if(r.day<today)return r.kind!=='Event';
  const d=new Date(today+'T12:00:00Z');
  d.setUTCDate(d.getUTCDate()+(period==='week'?6:0));
  return r.day<=d.toISOString().slice(0,10);
}
export function localDay(d=new Date()) {
  return [String(d.getFullYear()).padStart(4,'0'),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
}
export function entryTime(r:Entry,day:string) {
  const label=r.kind==='Due'&&r.day<day?'Overdue':r.kind==='Start'&&r.day<day?'Carry forward':r.kind;
  return [r.day||'Undated',r.time,label,r.repeat].filter(Boolean).join(' · ');
}
