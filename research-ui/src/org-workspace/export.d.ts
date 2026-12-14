/** Plan handles only identify a parsed edition in this module. No source path grants access. */
declare const edition:unique symbol;
export interface ReadingPlan {
  readonly [edition]:true;
  readonly title?:string;
  readonly files:readonly string[];
  readonly metadata:Readonly<{author?:string; date?:string; language?:string}>;
}
export type ResolvePath = (base:string, relative:string)=>string;
export function plan(text:string,path:string,resolvePath?:ResolvePath):ReadingPlan;
export function printHTML(handle:ReadingPlan,options:{
  title:string; code?:boolean; tasks?:boolean; author?:boolean;
  images?:Map<string,string>; numbered?:boolean;
}):{html:string; notes:string[]; counts:{fig:number; tbl:number; eqno:number}};
