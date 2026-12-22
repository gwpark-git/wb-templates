/** Small entry point for editors without the React reader. */
import type {OrgDocument} from '../org';
import type {ResolvePath} from './export.js';
export {parseOrg,managedFigure,figureLink,codeSummary,codeRanges} from '../org';
export {orgPictures,answerPictures,pictureParts,hasPictureSyntax} from './pictures';
export {agendaRows, calendarDate, compare, entryTime, included, localDay as day, type Entry} from './agenda';
export function refreshDelay(text:string):number;
export interface Fold {from:number; to:number}
export function foldPlan(text:string,row:number,whole:boolean,folds:Fold[]):{
  before:Fold[]; next:Fold[]; label:string
};
export function locate(org:OrgDocument,term:string):number;
export function stamp(date:string,time?:string):string;
export function localTime(now?:Date):string;
export function starter(title:string,now?:Date):string;
export type CaptureKind='task'|'deadline'|'event'|'note'|'reading';
export const templates:Readonly<Record<CaptureKind,string>>;
export interface Capture {
  kind:CaptureKind; title:string; body:string; date:string; time:string; tags:string;
}
export function capture(record:Capture,now?:Date):string;
export function parseEntry(value:string):{entry:Capture & {created:Date; scheduled:boolean};raw:string};
export type Insertion='file'|'figure'|'python'|'equation';
export function snippet(kind:Insertion,fields:{path:string; title:string; body:string},text:string,base:string,resolvePath?:ResolvePath):string;
