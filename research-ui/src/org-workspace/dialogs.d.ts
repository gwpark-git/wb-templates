/** Dialogs take operations from their host. They have no transport or storage of their own. */
import type {ResolvePath} from './export.js';
import type {parseEntry,Insertion} from './tools.js';
type MaybeAsync<T>=Promise<T>|T;
type Action=()=>MaybeAsync<void>;
export interface Dialog {
  root:HTMLDialogElement; body:HTMLElement;
  say(message:string,bad?:boolean):void; close():void; run(action:Action):Promise<void>;
  cleanup:Array<()=>void>; action(text:string,fn:Action,primary?:boolean):HTMLButtonElement;
}
export function el<T extends keyof HTMLElementTagNameMap>(tag:T,text?:string,cls?:string):HTMLElementTagNameMap[T];
export function button(text:string,action:Action,cls?:string):HTMLButtonElement;
export function row(...children:HTMLElement[]):HTMLElement;
export function input(value?:string,placeholder?:string,max?:number):HTMLInputElement;
export function field(name:string,node:HTMLElement):HTMLLabelElement;
export function check(name:string,enabled?:boolean):[HTMLInputElement,HTMLLabelElement];
export function note(error:unknown):string;
export function notice(text:string):void;
export function box(title:string,subtitle?:string,extraClass?:string):Dialog;
type Paste=(value:ReturnType<typeof parseEntry>)=>boolean|void;
export function pasteEntry(apply:Paste,host:{read:()=>Promise<string>;dialog?:typeof box}):Promise<void>;
export function showInsert(kind:Insertion,host:{
  expected:{path:string;text:string};resolvePath:ResolvePath;insert(text:string):void;afterInsert?():void;dialog?:typeof box
}):void;
export interface Registration {profile:string;group:string;path:string}
export interface Registry {
  names:string[]; data:Registration[]; failed?:boolean; available(row:Registration):boolean;
  save(next:Registration[]):Promise<void>;
}
export interface Visit {path:string;version:string;line?:number;addition?:string}
export interface OrganizerHost {
  path?:string; local:string; registry():Promise<Registry>;
  orgPath(path:string):string; get(path:string):Promise<unknown>; create(folder:string):Promise<string>;
  readOrg(path:string):Promise<{path:string;version:string;text:string;dirty:boolean}>;
  visit(payload:Visit,dialog:Dialog,valid?:()=>boolean):Promise<void>;
  paste(apply:Paste):Promise<void>; copy(text:string):Promise<void>; dialog?:typeof box;
  labels?:Partial<Record<'account'|'path'|'editor'|'origin'|'other',string>>;
}
export function showOrganizer(mode:'manage'|'capture'|'agenda',host:OrganizerHost):Promise<Dialog|undefined>;
