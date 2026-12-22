import {figureLink} from '../org';
// A managed result can sit between a source block and its native passage link.
// Line ends below are one-based and inclusive, like OrgBlock.lineEnd.
export const passageMarker=/^(?:(.*) )?<<wb-p-([a-f0-9]{8,32})>> \[\[file:([^\[\]]+)::#wb-c-\2\]\[(C[1-9]\d{0,3})\]\]$/;

export function attachedResult(lines,block){
  if(block.kind!=='source'||lines[block.lineEnd]!=='')return null;
  const name=lines[block.lineStart-2]?.match(/^#\+name:[ \t]*([a-z][a-z0-9_-]{0,70})\s*$/i)?.[1];
  const start=block.lineEnd+1;
  if(lines[start]!=='#+RESULTS:'+(name?' '+name:''))return null;
  let i=start+1;
  while(i<lines.length&&(/^: /.test(lines[i])||figureLink(lines[i])))i++;
  const digest=lines[i]?.match(/^# wb-result ([a-f0-9]{64})$/)?.[1];
  if(!digest||i===start+1)return null;
  return {end:i+1,digest,body:lines.slice(start,i).join('\n')};
}

export function unitEnd(doc,block){
  const end=attachedResult(doc.lines,block)?.end??block.lineEnd;
  const marker=doc.lines[end]===''&&doc.lines[end+1];
  return marker&&marker.startsWith('<<wb-p-')&&passageMarker.test(marker)?end+2:end;
}
