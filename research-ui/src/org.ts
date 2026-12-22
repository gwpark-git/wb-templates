/** Bounded read-only Org structure. Directives, links and code are inert content. */
import {sourceLines} from "./references";
import {extractEquations, type Equation} from "./equations";

export interface OrgBlock {
  kind: "paragraph" | "table" | "source" | "drawer" | "keyword" | "list" | "rule" | "math" | "comment" | "quote";
  lineStart: number; lineEnd: number; raw: string; startOffset: number; endOffset: number;
  language?: string; body?: string; rows?: Array<{line: number; cells: string[]; cellOffsets: number[]; separator: boolean}>;
  drawerName?: string;
  equation?: Equation;
}
export interface OrgHeading {
  id: string; referenceHeadingId?: string; explicitId?: string;
  level: number; title: string; todo?: string; tags: string[];
  lineStart: number; lineEnd: number; blocks: OrgBlock[]; children: OrgHeading[];
}
export interface OrgDocument {
  lines: string[]; title?: string; preamble: OrgBlock[]; sections: OrgHeading[];
  headings: OrgHeading[]; warnings: string[];
}

const DEFAULT_TODOS = ["TODO", "NEXT", "WAIT", "WAITING", "HOLD", "DONE", "CANCELLED", "CANCELED", "IN_PROGRESS"];
const headingPattern = /^(\*+)\s+(.+)$/;
const drawerPattern = /^\s*:([A-Za-z0-9_-]+):\s*$/;
const beginPattern = /^\s*#\+begin_([A-Za-z0-9_-]+)(?:\s+(.*))?$/i;
function explicitHeadingId(lines: string[], from: number): string | undefined {
  let index = from;
  while (index < lines.length && (!lines[index].trim() || /^\s*(?:SCHEDULED|DEADLINE|CLOSED):/.test(lines[index]))) index++;
  if (!/^\s*:PROPERTIES:\s*$/i.test(lines[index] ?? "")) return;
  let customId: string | undefined, id: string | undefined;
  for (index++; index < lines.length && !/^\s*:END:\s*$/i.test(lines[index]); index++) {
    if (headingPattern.test(lines[index])) break;
    const property = lines[index].match(/^\s*:(CUSTOM_ID|ID):\s*(.+?)\s*$/i);
    if (property?.[1].toUpperCase() === "CUSTOM_ID") customId = property[2];
    else if (property) id = property[2];
  }
  return customId ?? id;
}

export function parseOrg(text: string): OrgDocument {
  const lines = sourceLines(text);
  const offsets = [0];
  for (const match of text.matchAll(/\r\n|\n|\r/g)) if (match.index! + match[0].length < text.length) offsets.push(match.index! + match[0].length);
  const displayEquations = new Map(extractEquations(text).filter(equation => equation.display).map(equation => [equation.lineStart, equation]));
  const document: OrgDocument = {lines, preamble: [], sections: [], headings: [], warnings: []};
  const todoWords = new Set(DEFAULT_TODOS);
  const stack: OrgHeading[] = [];
  let current: OrgHeading | undefined;
  const append = (block: OrgBlock) => (current ? current.blocks : document.preamble).push(block);
  const block = (kind: OrgBlock["kind"], start: number, end: number, extra: Partial<OrgBlock> = {}) => {
    const startOffset = offsets[start], endOffset = offsets[end] + lines[end].length;
    append({kind, lineStart: start + 1, lineEnd: end + 1, raw: text.slice(startOffset, endOffset), startOffset, endOffset, ...extra});
  };
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {i++; continue;}
    const equation = displayEquations.get(i + 1);
    if (equation) {block("math", i, equation.lineEnd - 1, {equation}); i = equation.lineEnd; continue;}
    const heading = line.match(headingPattern);
    if (heading) {
      let title = heading[2], todo: string | undefined;
      const firstWord = title.split(/\s/, 1)[0];
      if (todoWords.has(firstWord)) {todo = firstWord; title = title.slice(firstWord.length).trimStart();}
      const tagSuffix = title.match(/\s+(:[^\s:]+(?::[^\s:]+)*:)\s*$/);
      const tags = tagSuffix ? tagSuffix[1].slice(1, -1).split(":") : [];
      if (tagSuffix) title = title.slice(0, tagSuffix.index).trimEnd();
      const level = heading[1].length;
      while (stack.length && stack.at(-1)!.level >= level) stack.pop()!.lineEnd = i;
      const explicitId = explicitHeadingId(lines, i + 1);
      const section: OrgHeading = {id: explicitId ?? `heading-l${i + 1}`,
        ...(explicitId ? {explicitId, referenceHeadingId: explicitId} : {}), level,
        title, ...(todo ? {todo} : {}), tags, lineStart: i + 1, lineEnd: lines.length,
        blocks: [], children: []};
      if (stack.length) stack.at(-1)!.children.push(section); else document.sections.push(section);
      stack.push(section); current = section; document.headings.push(section); i++; continue;
    }
    const begin = line.match(beginPattern);
    if (begin) {
      const start = i++, name = begin[1].toLowerCase();
      const end = new RegExp(`^\\s*#\\+end_${name}\\s*$`, "i");
      while (i < lines.length && !end.test(lines[i])) i++;
      const closed = i < lines.length;
      block(name === "comment" ? "comment" : name === "quote" ? "quote" : "source", start, closed ? i : lines.length - 1,
        {language: name === "src" ? (begin[2]?.split(/\s+/)[0] || "text") : `org-${name}`,
          body: text.slice(offsets[start + 1] ?? text.length, offsets[i] ?? text.length).replace(/(?:\r\n|\r|\n)$/, "")});
      if (!closed) document.warnings.push(`Unclosed ${name} block at line ${start + 1}; displayed as source.`);
      if (closed) i++;
      continue;
    }
    if (/^\s*#(?:\s|$)/.test(line)) {
      const start = i++;
      while (i < lines.length && /^\s*#(?:\s|$)/.test(lines[i])) i++;
      block("comment", start, i - 1, {body: lines.slice(start, i).map(value => value.replace(/^\s*#\s?/, "")).join("\n")});
      continue;
    }
    const drawer = line.match(drawerPattern);
    if (drawer && drawer[1].toUpperCase() !== "END") {
      const start = i++;
      while (i < lines.length && !/^\s*:END:\s*$/i.test(lines[i]) && !headingPattern.test(lines[i])) i++;
      const closed = /^\s*:END:\s*$/i.test(lines[i] ?? "");
      block("drawer", start, closed ? i : Math.max(start, i - 1), {drawerName: drawer[1]});
      if (!closed) document.warnings.push(`Unclosed drawer at line ${start + 1}.`);
      if (closed) i++;
      continue;
    }
    if (/^\s*\|/.test(line)) {
      const start = i;
      const rows: NonNullable<OrgBlock["rows"]> = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) {
        const firstPipe = lines[i].indexOf("|"), lastPipe = lines[i].lastIndexOf("|");
        const value = lines[i].slice(firstPipe + 1, lastPipe > firstPipe && !lines[i].slice(lastPipe + 1).trim() ? lastPipe : undefined);
        let column = firstPipe + 1;
        const pieces = value.split("|");
        const cellOffsets = pieces.map(cell => {const offset = offsets[i] + column + (cell.match(/^\s*/)?.[0].length ?? 0); column += cell.length + 1; return offset;});
        rows.push({line: i + 1, cells: pieces.map(cell => cell.trim()), cellOffsets, separator: /^[\s|:+-]+$/.test(value)}); i++;
      }
      block("table", start, i - 1, {rows}); continue;
    }
    if (/^\s*#\+[A-Za-z0-9_-]+:/.test(line)) {
      const title = line.match(/^\s*#\+title:\s*(.*)$/i);
      if (title) document.title = title[1];
      const todo = line.match(/^\s*#\+(?:seq_)?todo:\s*(.*)$/i);
      if (todo) for (const word of todo[1].split(/\s+/)) if (word && word !== "|") todoWords.add(word.replace(/\(.*\)$/, ""));
      block("keyword", i, i); i++; continue;
    }
    if (/^\s*-{5,}\s*$/.test(line)) {block("rule", i, i); i++; continue;}
    const start = i;
    const list = /^\s*(?:[-+]|\d+[.)])\s+/.test(line);
    i++;
    while (i < lines.length && lines[i].trim() && !headingPattern.test(lines[i]) && !beginPattern.test(lines[i])
        && !displayEquations.has(i + 1) && !drawerPattern.test(lines[i]) && !/^\s*(?:\||#(?:\s|$)|#\+[A-Za-z0-9_-]+:|-{5,}\s*$)/.test(lines[i])
        && (list ? /^\s*(?:[-+]|\d+[.)])\s+/.test(lines[i]) || /^\s+\S/.test(lines[i]) : !/^\s*(?:[-+]|\d+[.)])\s+/.test(lines[i]))) i++;
    block(list ? "list" : "paragraph", start, i - 1);
  }
  const counts = new Map<string, number>();
  for (const heading of document.headings) if (heading.explicitId) counts.set(heading.explicitId, (counts.get(heading.explicitId) ?? 0) + 1);
  for (const heading of document.headings) {
    if (heading.explicitId && counts.get(heading.explicitId)! > 1) {
      document.warnings.push(`Duplicate heading ID at line ${heading.lineStart}; line reference used.`);
      heading.id = `heading-l${heading.lineStart}`; delete heading.referenceHeadingId;
    }
  }
  return document;
}

export function headingForLines(document: OrgDocument, start: number, end = start): OrgHeading | undefined {
  return [...document.headings].reverse().find(heading => start >= heading.lineStart && end <= heading.lineEnd);
}

/** Reading hints only. These confer no permission to send, render HTML or rerun a block. */
export function aiQuestion(block: OrgBlock) {
  return block.kind === "source" && /^#\+begin_ai[ \t]*$/i.test(block.raw.split(/\r\n|\r|\n/,1)[0]) &&
    /(?:^|[\n\r])#\+end_ai[ \t]*$/i.test(block.raw);
}
/** Strict relative PNGs produced by the Org host. Bare names are legacy reads. */
export function managedFigure(value: unknown): value is string {
  return typeof value === "string" &&
    /^(?:figures\/)?wb-fig-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}-[1-8]\.png$/.test(value);
}
export function figureLink(line: string) {
  if (!line.startsWith("[[file:") || !line.endsWith("]]")) return null;
  const path = line.slice(7, -2);
  return managedFigure(path) ? path : null;
}

/** Fold the body and closing delimiter only. Never conceal a broken boundary,
 * a literal example, an AI input, a new empty block or a following heading. */
export function codeSummary(doc: OrgDocument, b: OrgBlock) {
  const header = doc.lines[b.lineStart - 1];
  if (b.kind !== "source" || !b.body?.trim() || !/^\s*#\+begin_src(?:\s|$)/i.test(header) ||
      !/^\s*#\+end_src\s*$/i.test(doc.lines[b.lineEnd - 1]) ||
      /^(?:\*+\s|[ \t]*#\+begin_src(?:\s|$))/im.test(b.body)) return null;
  let name = "", caption = "";
  for (let i = b.lineStart - 2; i >= 0; i--) {
    const key = /^\s*#\+(name|caption|attr_\w+):[ \t]*(.*)/i.exec(doc.lines[i]);
    if (!key) break;
    if (key[1].toLowerCase() === "name") name ||= key[2].trim();
    if (key[1].toLowerCase() === "caption") caption ||= key[2].trim();
  }
  const lines = b.lineEnd - b.lineStart - 1;
  const title = caption || name;
  return {from: b.startOffset + header.length, to: b.endOffset, lines,
    label: [title, b.language || "code", lines + (lines === 1 ? " line" : " lines")].filter(Boolean).join(" · ")};
}
export function codeRanges(doc: OrgDocument) {
  const ranges = [];
  for (const blocks of [doc.preamble, ...doc.headings.map(h => h.blocks)]) {
    for (const block of blocks) {
      const summary = codeSummary(doc, block);
      if (summary) ranges.push(summary);
    }
  }
  return ranges;
}
export function resultLabel(doc: OrgDocument, headerLine: number) {
  return doc.lines[headerLine - 2] === "" && /^#\+end_ai[ \t]*$/i.test(doc.lines[headerLine - 3] || "")
    ? "AI response" : "Result";
}
export function resultLines(doc: OrgDocument, block: OrgBlock) {
  if (block.kind !== "paragraph" || !/^#\+results:/i.test(doc.lines[block.lineStart - 2] || "")) return null;
  const lines = doc.lines.slice(block.lineStart - 1, block.lineEnd);
  let split = 0;
  while (split < lines.length && lines[split].startsWith(": ")) split++;
  if (!split || lines.slice(split).some(s => !figureLink(s))) return null;
  return {text: lines.slice(0, split).map(s => s.slice(2)).join("\n"), pictures: lines.slice(split), start: block.lineStart + split,
    label: resultLabel(doc, block.lineStart - 1)};
}
