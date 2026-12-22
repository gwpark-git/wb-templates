/** Standalone, embedded figures. No host paths, DOM insertion, network or execution.
 * The source remains authoritative. Positions are one-based and inclusive. */
import {resultLines, type OrgBlock, type OrgDocument} from "../org";

export interface Picture {
  readonly src: string; readonly alt: string; readonly width: number; readonly height: number;
}
export interface PictureSpan {lineStart: number; lineEnd: number; image?: Picture}
export type PictureIndex = Map<OrgBlock, PictureSpan[]>;
const dimensions = (w: number, h: number) => w >= 1 && h >= 1 && w <= 4096 && h <= 4096 && w*h <= 6000000;
const fragment = /^[A-Za-z_][\w.-]{0,80}$/;
const svgNamespace = "http://www.w3.org/2000/svg";
const shapes = new Set("path rect circle ellipse line polyline polygon".split(" "));
const resources = new Set("pattern marker linearGradient radialGradient".split(" "));
const elements = new Set(["svg", "defs", "g", "use", "stop", "title", "desc", "text", "tspan", ...shapes, ...resources]);
const numeric = new Set(("x y x1 y1 x2 y2 r rx ry cx cy fx fy dx dy width height viewBox points offset refX refY markerWidth markerHeight " +
  "stroke-width stroke-dasharray stroke-dashoffset stroke-miterlimit font-size letter-spacing opacity fill-opacity stroke-opacity stop-opacity").split(" "));
const words = new Set(("stroke-linecap stroke-linejoin fill-rule text-anchor font-family font-style font-weight dominant-baseline " +
  "baseline-shift patternUnits patternContentUnits gradientUnits markerUnits orient preserveAspectRatio").split(" "));
const numbers = (s: string) => {
  const values = s.match(/[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/g) || [];
  return values.length > 0 && values.length <= 12000 && values.every(x => Number.isFinite(+x) && Math.abs(+x) <= 100000);
};
const encode = (s: string) => {
  const a = new TextEncoder().encode(s);
  let b = "";
  for (let i=0; i<a.length; i+=8192) b += String.fromCharCode(...a.subarray(i,i+8192));
  return btoa(b);
};
const base64 = (s: string) => {
  if (s.length % 4 || !/^[a-zA-Z0-9+/]+={0,2}$/.test(s)) throw Error("Invalid base64.");
  return atob(s);
};

function png(data: string, alt: string): Picture | undefined {
  const bin = base64(data);
  if (!bin.startsWith("\x89PNG\r\n\x1a\n\0\0\0\rIHDR")) return;
  const u32 = (i: number) => ((bin.charCodeAt(i)<<24 | bin.charCodeAt(i+1)<<16 | bin.charCodeAt(i+2)<<8 | bin.charCodeAt(i+3))>>>0);
  const width = u32(16), height = u32(20);
  if (!dimensions(width,height)) return;
  let pixels = false;
  for (let pos=8, i=0; pos+12 <= bin.length && i<512; i++) {
    const n=u32(pos), kind=bin.slice(pos+4,pos+8);
    if (pos+12+n > bin.length || ["acTL","fdAT","fcTL"].includes(kind) || (kind==="IHDR" && pos!==8)) return;
    if (kind==="IDAT" && n) pixels=true;
    if (kind==="IEND" && !n && pixels && pos+12===bin.length)
      return {width,height,alt:alt || "Embedded PNG figure",src:"data:image/png;base64,"+data};
    pos+=12+n;
  }
}

/** Parse an isolated XML document. Only serialize the checked static vocabulary.
 * Local paints and markers cannot themselves pull in other resources. A use
 * can reference only a single leaf shape. Browser SVG image mode is the sink. */
function vector(source: string, alt: string): Picture | undefined {
  let xml=source.trim().replace(/^<\?xml\s+version=["']1\.0["'](?:\s+encoding=["']UTF-8["'])?\s*\?>\s*/i,"");
  if (typeof DOMParser==="undefined" || xml.length>180000 || !/^<svg[\s>]/.test(xml) ||
      !/<\/svg\s*>$/.test(xml) || /<\?|<!|[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(xml) ||
      xml.split("<",3002).length>3000) return;
  if (!/^<svg\b[^>]*\sxmlns\s*=/.test(xml)) xml=xml.replace(/^<svg/, '<svg xmlns="'+svgNamespace+'"');
  const doc = new DOMParser().parseFromString(xml,"image/svg+xml"), root=doc.documentElement;
  if (root.localName!=="svg" || doc.childNodes.length!==1 || doc.getElementsByTagName("parsererror").length) return;
  const view=(root.getAttribute("viewBox")||"").trim().split(/[\s,]+/).map(Number);
  if (root.hasAttribute("viewBox") && (view.length!==4 || !view.every(Number.isFinite) || view[2]<=0 || view[3]<=0)) return;
  const dimension=(k:string, v:number) => Number((root.getAttribute(k)||String(v)).replace(/px$/,""));
  const width=dimension("width",view[2]), height=dimension("height",view[3]);
  if (!dimensions(width,height)) return;
  const ids=new Map<string,Element>(), refs: Array<[string,string]>=[];
  let nodes=0, lines=0;
  function check(el: Element, depth: number, internal: boolean): boolean {
    const tag=el.localName;
    if (++nodes>1200 || depth>32 || el.namespaceURI!==svgNamespace || el.prefix || !elements.has(tag) ||
        (tag==="svg" && el!==root) || el.attributes.length>40) return false;
    internal ||= resources.has(tag) || tag==="defs";
    if (tag==="use" && (internal || el.children.length || el.hasAttribute("href")===el.hasAttribute("xlink:href"))) return false;
    if (shapes.has(tag) && el.children.length) return false;
    if (tag==="pattern" && !["width","height"].every(k => Number(el.getAttribute(k))>=1)) return false;
    for (const attr of Array.from(el.attributes)) {
      const k=attr.name, v=attr.value.trim();
      if (k==="xmlns" && el===root && v===svgNamespace) continue;
      if (k==="xmlns:xlink" && el===root && v==="http://www.w3.org/1999/xlink") continue;
      if (k==="id") {
        if (!fragment.test(v) || ids.has(v)) return false;
        ids.set(v,el);
      } else if (k==="href" || k==="xlink:href") {
        if (tag!=="use" || !v.startsWith("#") || !fragment.test(v.slice(1))) return false;
        refs.push(["shape",v.slice(1)]);
      } else if (/^(?:fill|stroke|stop-color|marker-(?:start|mid|end))$/.test(k)) {
        const ref=/^url\(#([a-zA-Z_][\w.-]{0,80})\)$/.exec(v);
        if (ref) {
          if (internal || k==="stop-color" || el===root) return false;
          refs.push([k.startsWith("marker-")?"marker":"paint",ref[1]]);
        } else if (!/^(?:#[a-f0-9]{3,8}|[a-z]{1,24}|rgba?\([\d.,%\s]+\))$/i.test(v)) return false;
      } else if (k==="d" && tag==="path") {
        if (!/^[\s,.\d+\-eEmMlLcChHvVqQtTsSaAzZ]+$/.test(v) || !numbers(v) || (lines+=v.length)>100000) return false;
      } else if (numeric.has(k)) {
        if (k==="stroke-dasharray" && v==="none") continue;
        if (!/^[\d.,eE+\-\s%]+(?:px|pt|em)?$/.test(v) || !numbers(v)) return false;
      } else if (words.has(k)) {
        if (v.length>150 || !/^[\p{L}\d., "':%_\-]+$/u.test(v)) return false;
      } else if (k==="transform" || k==="gradientTransform" || k==="patternTransform") {
        if (v.length>500 || !/^(?:(?:matrix|scale|translate|rotate|skewX|skewY)\([\d.,eE+\-\s]+\)[,\s]*)+$/.test(v) || !numbers(v)) return false;
      } else return false;
    }
    for (const child of Array.from(el.childNodes)) {
      if (child.nodeType===3) continue;
      if (child.nodeType!==1 || !check(child as Element,depth+1,internal)) return false;
    }
    return true;
  }
  if (!check(root,0,false) || refs.length>256) return;
  let reused=0;
  for (const [kind,id] of refs) {
    const target=ids.get(id);
    if (!target) return;
    if (kind==="shape") {
      if (!shapes.has(target.localName) || (reused+=(target.getAttribute("d")||target.getAttribute("points")||"").length)>200000) return;
    } else if (kind==="marker" ? target.localName!=="marker" : !["linearGradient","radialGradient","pattern"].includes(target.localName)) return;
  }
  root.setAttribute("width",String(width)); root.setAttribute("height",String(height));
  const title=root.getElementsByTagName("title")[0]?.textContent?.trim().slice(0,240);
  return {width,height,alt:alt || title || "Embedded SVG figure",
    src:"data:image/svg+xml;base64,"+encode(new XMLSerializer().serializeToString(root))};
}

export function readPicture(value: string, alt=""): Picture | undefined {
  if (value.length>400000 || alt.length>512) return;
  try {
    const v=value.trim();
    if (/^<(?:svg\b|\?xml\b)/.test(v)) return vector(v,alt);
    if (/^data:image\/png;base64,/i.test(v)) return png(v.slice(v.indexOf(",")+1),alt);
    const prefix=/^data:image\/svg\+xml(?:;charset=utf-8|;utf8)?(;base64)?,/i.exec(v);
    if (!prefix) return;
    const body=v.slice(prefix[0].length);
    return vector(prefix[1] ? new TextDecoder("utf-8",{fatal:true}).decode(Uint8Array.from(base64(body),c=>c.charCodeAt(0))) :
      decodeURIComponent(body),alt);
  } catch { return; }
}

type Budget = {remaining: number; bytes: number; area: number};
const budget=(): Budget => ({remaining:24,bytes:2400000,area:24000000});
function admit(b: Budget,image?: Picture): image is Picture {
  if (!image || !b.remaining || b.bytes<image.src.length || b.area<image.width*image.height) return false;
  b.remaining--; b.bytes-=image.src.length; b.area-=image.width*image.height; return true;
}
const dest = (s:string) => s.startsWith("<") && s.endsWith(">") ? s.slice(1,-1) : s;
const key = (s:string) => s.trim().replace(/[ \t]+/g," ").toLowerCase();
const fence = /^\s*(\x60{3,}|~{3,})[ \t]*(.*)$/;
const isData = /^<?data:image\/(?:svg\+xml|png)[;,]/i;
const isCandidate = /(?:data:image\/(?:svg\+xml|png)[;,]|<svg[\s>])/i;
export const hasPictureSyntax = (text:string) => text.length<=600000 && isCandidate.test(text);

/** Only lone image lines qualify. Resolve a unique definition in this group.
 * Separate groups keep unresolved text, including references in other headings. */
function scan(groups: {lines: string[]; start: number}[], limits:Budget): PictureSpan[] {
  const defs=new Map<string,{line:number; value:string} | null>();
  const pending: Array<{lineStart:number; lineEnd:number; alt:string; value?:string; ref?:string}>=[];
  for (const {lines,start} of groups) {
    for (let i=0;i<lines.length;i++) {
      const line=lines[i].trim(), lineStart=start+i;
      const f=fence.exec(line);
      if (f) {
        const first=i+1;
        while (++i<lines.length) {
          const close=fence.exec(lines[i].trim());
          if (close && !close[2] && close[1][0]===f[1][0] && close[1].length>=f[1].length) break;
        }
        if (i<lines.length && /^(?:xml|svg)?$/i.test(f[2]))
          pending.push({lineStart,lineEnd:start+i,alt:"",value:lines.slice(first,i).join("\n")});
        continue;
      }
      if (/^<(?:svg\b|\?xml\b)/.test(line)) {
        const first=i;
        while (i+1<lines.length && !/<\/svg\s*>/.test(lines[i]) && !/^\s*<(?:svg\b|\?xml\b)/.test(lines[i+1])) i++;
        if (/^<\?xml\b/.test(line) && i===first && /^\s*<svg\b/.test(lines[i+1]||"")) {
          i++;
          while (i+1<lines.length && !/<\/svg\s*>/.test(lines[i])) i++;
        }
        if (/<\/svg\s*>\s*$/.test(lines[i]))
          pending.push({lineStart,lineEnd:start+i,alt:"",value:lines.slice(first,i+1).join("\n")});
        continue;
      }
      const def=/^\[([^\]\n]{1,200})\]:[ \t]*(.*)$/.exec(line);
      if (def) {
        const id=key(def[1]);
        defs.set(id,defs.has(id) || !isData.test(def[2]) ? null : {line:lineStart,value:dest(def[2])});
        continue;
      }
      const inline=/^!\[([^\]\n]{0,512})\]\((.+)\)$/.exec(line);
      const ref=/^!\[([^\]\n]{0,512})\]\[([^\]\n]{0,200})\]$/.exec(line);
      if (ref) pending.push({lineStart,lineEnd:lineStart,alt:ref[1],ref:key(ref[2]||ref[1])});
      else if (inline && isData.test(inline[2])) pending.push({lineStart,lineEnd:lineStart,alt:inline[1],value:dest(inline[2])});
      else if (isData.test(line)) pending.push({lineStart,lineEnd:lineStart,alt:"",value:dest(line)});
    }
  }
  const spans:PictureSpan[]=[], hidden=new Set<number>(), cache=new Map<string,Picture|undefined>();
  for (const p of pending) {
    if (!limits.remaining) break;
    const def=p.ref && defs.get(p.ref);
    const value=p.value || (def && def.value);
    if (!value) continue;
    if (!cache.has(value)) cache.set(value,readPicture(value));
    const picture=cache.get(value);
    if (!admit(limits,picture)) continue;
    spans.push({lineStart:p.lineStart,lineEnd:p.lineEnd,image:p.alt ? {...picture,alt:p.alt} : picture});
    if (def) hidden.add(def.line);
  }
  for (const line of hidden) spans.push({lineStart:line,lineEnd:line});
  return spans.sort((a,b)=>a.lineStart-b.lineStart);
}

export function answerPictures(text:string): PictureSpan[] {
  if (!hasPictureSyntax(text)) return [];
  const lines=text.split(/\r\n?|\n/,14001);
  return lines.length>14000 ? [] : scan([{lines,start:1}],budget());
}
export function orgPictures(doc:OrgDocument): PictureIndex {
  const index:PictureIndex=new Map(), limits=budget();
  if (doc.lines.length>14000 || !hasPictureSyntax(doc.lines.join("\n"))) return index;
  for (const blocks of [doc.preamble,...doc.headings.map(h=>h.blocks)]) {
    const groups: {lines:string[]; start:number}[]=[], byLine=new Map<number,OrgBlock>();
    for (const b of blocks) {
      if (!limits.remaining) break;
      if (b.kind==="source" && /^(svg|xml)$/i.test(b.language||"") && /^\s*#\+end_src\s*$/i.test(doc.lines[b.lineEnd-1])) {
        const image=readPicture(b.body||"");
        if (admit(limits,image)) index.set(b,[{lineStart:b.lineStart,lineEnd:b.lineEnd,image}]);
      }
      if (b.kind!=="paragraph") continue;
      const result=resultLines(doc,b);
      if (result) {
        if (result.label==="AI response") {
          const p=scan([{start:b.lineStart,lines:result.text.split("\n")}],limits);
          if (p.length) index.set(b,p);
        }
        continue;
      }
      const lines=doc.lines.slice(b.lineStart-1,b.lineEnd);
      groups.push({lines,start:b.lineStart});
      for (let i=b.lineStart;i<=b.lineEnd;i++) byLine.set(i,b);
    }
    for (const span of scan(groups,limits)) {
      const b=byLine.get(span.lineStart)!;
      if (!index.has(b)) index.set(b,[]);
      index.get(b)!.push(span);
    }
  }
  return index;
}

/** Preserve the offsets of prose either side of a figure. A matched definition
 * has no visible text but retains a source location in the editor. */
export function pictureParts(lines:string[], start:number, spans:PictureSpan[]) {
  const parts: Array<PictureSpan & {text?:string}>=[];
  let at=start;
  function prose(end:number) {
    if (end>at) parts.push({lineStart:at,lineEnd:end-1,text:lines.slice(at-start,end-start).join("\n")});
  }
  for (const span of spans) {
    prose(span.lineStart);
    if (span.image) parts.push(span);
    at=span.lineEnd+1;
  }
  prose(start+lines.length);
  return parts;
}
