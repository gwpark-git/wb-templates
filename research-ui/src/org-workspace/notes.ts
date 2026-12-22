/** Verify imported notes against the exact object, edition and source characters. */
import {extractEquations, headingForLines, makeTextReference, parseOrg, sourceLines,
  type ReferenceDraft, type LineLocator} from '../index';

export interface Snapshot {id:string; name:string; version:string; text:string}
export interface Note {id:string; ref:ReferenceDraft; body:string; time:string; resolved:boolean}
const schema='wb.org.passage-notes.v1';
export const maxBytes=1024*1024;
const size=(s:string)=>new TextEncoder().encode(s).length;
function valid(ok:unknown):asserts ok {if (!ok) throw Error('This passage does not match the document and exact source version.');}
function keys(obj:object, required:string[], optional:string[]=[]){
  valid(obj && typeof obj==='object' && !Array.isArray(obj) && required.every(k=>Object.hasOwn(obj,k)) &&
    Object.keys(obj).every(k=>required.includes(k)||optional.includes(k)));
}

export function evidence(s:Snapshot) {
  const check=inspectRange(s,16384);
  return (ref:ReferenceDraft)=>{check(ref);return ref;};
}

// Convert an exact source reference to editor UTF-16 offsets. Equation
// positions include the original delimiters. Never locate by quote alone.
export function questionRange(s:Snapshot,ref:ReferenceDraft) {
  if(size(ref.quote||'')>131072)throw Error('Select a shorter passage for this question.');
  return inspectRange(s,131072)(ref);
}

function inspectRange(s:Snapshot,limit:number) {
  const org=parseOrg(s.text), lines=sourceLines(s.text), chars=Array.from(s.text);
  const equations=extractEquations(s.text,{format:'org'});
  return (ref:ReferenceDraft)=>{
    keys(ref,['object_id','source_version','locator','quote']);
    valid(ref.object_id===s.id && ref.source_version===s.version && typeof ref.quote==='string' &&
      ref.quote.length>0 && size(ref.quote)<=limit);
    const loc=ref.locator as LineLocator;
    keys(loc,['line_start','line_end'],['heading_id','equation_id','text_start','text_end']);
    const {line_start:a,line_end:b,text_start:x,text_end:y}=loc;
    valid(Number.isInteger(a) && Number.isInteger(b) && a>0 && b>=a && b<=lines.length);
    if (loc.heading_id!==undefined) valid(headingForLines(org,a,b)?.referenceHeadingId===loc.heading_id);
    if (loc.equation_id!==undefined) {
      const eq=equations.find(e=>e.id===loc.equation_id && e.lineStart===a && e.lineEnd===b && e.latex===ref.quote);
      valid(x===undefined && y===undefined && eq);
      return {from:eq.startOffset,to:eq.endOffset};
    } else if (x!==undefined || y!==undefined) {
      valid(typeof x==='number' && typeof y==='number' && Number.isInteger(x) && Number.isInteger(y) &&
        x>=0 && y>x && y<=chars.length);
      const from=chars.slice(0,x).join('').length,to=from+chars.slice(x,y).join('').length;
      const exact=makeTextReference(s.id,s.version,s.text,from,to);
      const where=exact.locator as LineLocator;
      valid(exact.quote===ref.quote && a===where.line_start && b===where.line_end);
      return {from,to};
    }
    valid(ref.quote===lines.slice(a-1,b).join('\n'));
    const from=lineOffset(s.text,a);
    return {from,to:from+ref.quote.length};
  };
}

export function lineOffset(text:string,line:number) {
  valid(Number.isSafeInteger(line)&&line>0);
  let from=0;
  for(let n=1;n<line;n++){
    from=text.indexOf('\n',from)+1;
    valid(from>0);
  }
  return from;
}

export function encodeNotes(notes:Note[]) {
  const text=JSON.stringify({schema,notes},null,2)+'\n';
  if (notes.length>64 || size(text)>maxBytes) throw Error('Export these notes before starting a new set (64 notes or 1 MiB).');
  return text;
}

export function mergeNotes(text:string, current:Note[], verify:ReturnType<typeof evidence>, snapshot:Snapshot) {
  valid(size(text)<=maxBytes);
  const value=JSON.parse(text);
  keys(value,['schema','notes']);
  valid(value.schema===schema && Array.isArray(value.notes) && value.notes.length>0 && value.notes.length<=64);
  const all=[...current];
  let skipped=0;
  for (const raw of value.notes) {
    keys(raw,['id','ref','time','body','resolved']);
    valid(typeof raw.id==='string' && /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(raw.id));
    valid(typeof raw.time==='string' && raw.time===new Date(raw.time).toISOString());
    valid(typeof raw.body==='string' && raw.body.trim() && raw.body.length<=4096 && typeof raw.resolved==='boolean');
    // Never auto-attach an older edition, even if a line happens to agree.
    valid(raw.ref && typeof raw.ref.source_version==='string' && /^[a-f0-9]{64}$/.test(raw.ref.source_version));
    if (raw.ref.object_id!==snapshot.id || raw.ref.source_version!==snapshot.version) {skipped++;continue;}
    verify(raw.ref);
    const old=all.find(n=>n.id===raw.id);
    if (old && JSON.stringify(old)!==JSON.stringify(raw)) throw Error('Conflicting versions of a note. No notes imported.');
    if (!old) all.push(raw);
  }
  valid(skipped<value.notes.length);
  encodeNotes(all);
  return {notes:all.sort((a,b)=>a.time.localeCompare(b.time)),skipped};
}

export function position(ref:ReferenceDraft) {
  const loc=ref.locator as LineLocator;
  return 'L'+loc.line_start+(loc.line_end===loc.line_start?'':'–'+loc.line_end)+
    (loc.text_start===undefined?'':' · characters '+loc.text_start+'–'+loc.text_end)+
    (loc.equation_id?' · '+loc.equation_id:'');
}

// A literal Markdown quotation stays inert even for raw HTML or code fences.
export function quotation(s:Snapshot, ref:ReferenceDraft) {
  const text=ref.quote || '';
  const fence='`'.repeat(Math.max(3, ...[...text.matchAll(/`+/g)].map(m=>m[0].length+1)));
  const name=s.name.replace(/[^\p{L}\p{N} _.-]/gu,'_');
  return [name+' · '+position(ref)+' · source '+s.version,'',fence+'text',text,fence]
    .join('\n').split('\n').map(line=>'> '+line).join('\n');
}
