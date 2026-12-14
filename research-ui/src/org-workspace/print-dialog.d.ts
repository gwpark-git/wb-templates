import type {ResolvePath} from './export.js';
import type {Dialog, box} from './dialogs.js';

export interface PrintHost {
  name:string; path:string; text:string; dirty:boolean;
  same():boolean;
  dialog?:typeof box;
  resolvePath?:ResolvePath;
  image(path:string):Promise<string>;
  download(filename:string,content:string,container:HTMLDialogElement):void;
  print(frame:HTMLIFrameElement):void;
}
export function showExport(host:PrintHost):Promise<Dialog>;
