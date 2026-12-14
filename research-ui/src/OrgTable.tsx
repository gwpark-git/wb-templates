import {useRef,useState,type ReactNode,type PointerEvent,type KeyboardEvent} from 'react';

type Row={line:number;cells:string[];cellOffsets:number[]};
const MIN_COLUMN=96,MAX_COLUMN=960;
export const orgColumnWidth=(value:number)=>Math.round(Math.max(MIN_COLUMN,Math.min(MAX_COLUMN,Number.isFinite(value)?value:240)));
const initialWidth=(index:number)=>index===0?208:240;

/** Local reading geometry only. Source cells, offsets, versions and callbacks stay unchanged.
 * The caller keys a table by source identity/version so widths cannot leak to another source.
 * Pointer dragging, Arrow keys, Home and double-click provide the same bounded resize.
 */
export function OrgTable({rows,header,renderCell}:{rows:Row[];header:boolean;renderCell:(text:string,offset:number)=>ReactNode}){
  const [changed,setChanged]=useState<Record<number,number>>({});
  const gesture=useRef<{id:number;index:number;x:number;width:number}|null>(null);
  const columns=rows.reduce((count,row)=>Math.max(count,row.cells.length),0);
  const width=(index:number)=>changed[index]??initialWidth(index);
  const setWidth=(index:number,value:number)=>setChanged(previous=>({...previous,[index]:orgColumnWidth(value)}));
  const start=(event:PointerEvent<HTMLSpanElement>,index:number)=>{
    if(event.button!==0)return;event.preventDefault();event.stopPropagation();
    gesture.current={id:event.pointerId,index,x:event.clientX,width:width(index)};event.currentTarget.setPointerCapture(event.pointerId);
  };
  const move=(event:PointerEvent<HTMLSpanElement>)=>{const g=gesture.current;if(!g||g.id!==event.pointerId)return;event.preventDefault();event.stopPropagation();setWidth(g.index,g.width+event.clientX-g.x);};
  const finish=(event:PointerEvent<HTMLSpanElement>,cancel=false)=>{const g=gesture.current;if(!g||g.id!==event.pointerId)return;event.stopPropagation();gesture.current=null;if(cancel)setWidth(g.index,g.width);if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);};
  const keys=(event:KeyboardEvent<HTMLSpanElement>,index:number)=>{
    if(!['ArrowLeft','ArrowRight','Home'].includes(event.key)||event.ctrlKey||event.metaKey||event.altKey)return;
    event.preventDefault();event.stopPropagation();setWidth(index,event.key==='Home'?initialWidth(index):width(index)+(event.key==='ArrowRight'?1:-1)*(event.shiftKey?32:8));
  };
  const resize=(index:number)=><span role="separator" aria-orientation="vertical" tabIndex={0} className="wb-org-column-resizer"
    aria-label={'Resize column '+(index+1)} aria-valuemin={MIN_COLUMN} aria-valuemax={MAX_COLUMN} aria-valuenow={width(index)} aria-valuetext={width(index)+' pixels'}
    title="Drag or use arrow keys to resize; Home or double-click resets"
    onPointerDown={event=>start(event,index)} onPointerMove={move} onPointerUp={event=>finish(event)} onPointerCancel={event=>finish(event,true)} onLostPointerCapture={()=>{gesture.current=null;}}
    onKeyDown={event=>keys(event,index)} onClick={event=>event.stopPropagation()} onDoubleClick={event=>{event.preventDefault();event.stopPropagation();setWidth(index,initialWidth(index));}}/>;
  const row=(value:Row,index:number,heading=false)=><tr key={value.line} data-source-line={value.line}>{value.cells.map((cell,column)=>{
    const contents=<>{renderCell(cell,value.cellOffsets[column])}{index===0&&resize(column)}</>;
    return heading?<th key={column} scope="col">{contents}</th>:<td key={column}>{contents}</td>;
  })}</tr>;
  return <div className="wb-org-table-scroll" tabIndex={0} aria-label="Source table; scroll horizontally for more columns">
    <table className="wb-org-resizable-table" style={{width:Array.from({length:columns},(_,index)=>width(index)).reduce((sum,value)=>sum+value,0)}}>
      <colgroup>{Array.from({length:columns},(_,index)=><col key={index} style={{width:width(index)}}/>)}</colgroup>
      {header&&rows[0]&&<thead>{row(rows[0],0,true)}</thead>}
      <tbody>{rows.slice(header?1:0).map((value,index)=>row(value,header?index+1:index))}</tbody>
    </table>
  </div>;
}
