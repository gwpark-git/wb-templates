/** Exact-source TeX extraction and deterministic identities; no renderer execution. */
import type {ReferenceDraft} from "./references";

export interface Equation {
  id: string; latex: string; source: string; lineStart: number; lineEnd: number;
  startOffset: number; endOffset: number; display: boolean;
  environment?: string; label?: string; diagnostics: string[];
}
export type MathSourceFormat = "org" | "text";

const ENVIRONMENTS = new Set(["equation", "equation*", "align", "align*", "alignat", "alignat*", "gather", "gather*", "multline", "multline*", "eqnarray", "eqnarray*", "displaymath"]);
function escaped(text: string, index: number): boolean {
  let backslashes = 0;
  for (let i = index - 1; i >= 0 && text[i] === "\\"; i--) backslashes++;
  return backslashes % 2 === 1;
}
export function fnv1aUtf8(text: string): string {
  let hash = 2166136261;
  for (const byte of new TextEncoder().encode(text)) hash = Math.imul(hash ^ byte, 16777619) >>> 0;
  return hash.toString(16).padStart(8, "0");
}
function lineAt(text: string, offset: number): number {
  return (text.slice(0, offset).match(/\r\n|\r|\n/g)?.length ?? 0) + 1;
}
function ignoredRanges(text: string, format: MathSourceFormat): Array<[number, number]> {
  const ranges: Array<[number, number]> = [];
  let offset = 0, block: {start: number; endMarker: RegExp} | null = null;
  for (const raw of text.match(/[^\r\n]*(?:\r\n|\r|\n|$)/g) ?? []) {
    if (!raw) continue;
    const line = raw.replace(/[\r\n]+$/, "");
    if (block) {
      if (block.endMarker.test(line)) {ranges.push([block.start, offset + raw.length]); block = null;}
    } else if (format === "org") {
      const begin = line.match(/^\s*#\+begin_(src|example|export|comment)\b/i);
      if (begin) block = {start: offset, endMarker: new RegExp(`^\\s*#\\+end_${begin[1]}\\s*$`, "i")};
      else if (/^\s*:[A-Za-z0-9_-]+:\s*$/.test(line) && !/^\s*:END:\s*$/i.test(line)) block = {start: offset, endMarker: /^\s*:END:\s*$/i};
      else if (/^\s*#(?:\s|\+)/.test(line)) ranges.push([offset, offset + raw.length]);
    } else if (/^\s*(```|~~~)/.test(line)) {
      const marker = line.trim().slice(0, 3);
      block = {start: offset, endMarker: new RegExp(`^\\s*${marker}\\s*$`)};
    }
    offset += raw.length;
  }
  if (block) ranges.push([block.start, text.length]);
  return ranges;
}
function commentFree(latex: string): string {
  return latex.split(/\r\n|\n|\r/).map(line => {
    for (let i = 0; i < line.length; i++) if (line[i] === "%" && !escaped(line, i)) return line.slice(0, i);
    return line;
  }).join("\n");
}

export function extractEquations(text: string, options: {format?: MathSourceFormat} = {}): Equation[] {
  const ignored = ignoredRanges(text, options.format ?? "org");
  const equations: Equation[] = [];
  const blocked = (index: number) => ignored.find(([start, end]) => index >= start && index < end);
  let i = 0;
  while (i < text.length) {
    const range = blocked(i);
    if (range) {i = range[1]; continue;}
    if (escaped(text, i)) {i++; continue;}
    let opener = "", closer = "", display = false, environment: string | undefined;
    const env = text.slice(i).match(/^\\begin\{([^{}]+)\}/);
    if (env && ENVIRONMENTS.has(env[1])) {opener = env[0]; closer = `\\end{${env[1]}}`; display = true; environment = env[1];}
    else if (text.startsWith("\\[", i)) {opener = "\\["; closer = "\\]"; display = true;}
    else if (text.startsWith("\\(", i)) {opener = "\\("; closer = "\\)";}
    else if (text.startsWith("$$", i)) {opener = "$$"; closer = "$$"; display = true;}
    else if (text[i] === "$" && text[i + 1] !== "$" && text[i - 1] !== "$" && !/\s/.test(text[i + 1] ?? " ")) {opener = "$"; closer = "$";}
    if (!opener) {i++; continue;}
    let end = i + opener.length;
    while (end < text.length) {
      if (!display && /[\r\n]/.test(text[end])) break;
      if (!blocked(end) && text.startsWith(closer, end) && !escaped(text, end)
          && (closer !== "$" || (!/\s/.test(text[end - 1] ?? " ") && text[end + 1] !== "$"))) break;
      end++;
    }
    if (end >= text.length || !text.startsWith(closer, end)) {i += opener.length; continue;}
    const endOffset = end + closer.length;
    const source = text.slice(i, endOffset);
    const latex = environment ? source : text.slice(i + opener.length, end);
    if (!latex.trim()) {i = endOffset; continue;}
    const labels = [...commentFree(latex).matchAll(/\\label\s*\{([^{}]+)\}/g)].map(match => match[1]);
    const label = labels.find(value => /^[A-Za-z0-9_:.-]{1,128}$/.test(value));
    equations.push({id: "", latex, source, startOffset: i, endOffset,
      lineStart: lineAt(text, i), lineEnd: lineAt(text, endOffset - 1), display,
      ...(environment ? {environment} : {}), ...(label ? {label} : {}),
      diagnostics: labels.some(value => !/^[A-Za-z0-9_:.-]{1,128}$/.test(value)) ? ["Unsupported equation label; source preserved."] : []});
    i = endOffset;
  }
  const labelCounts = new Map<string, number>(), occurrences = new Map<string, number>();
  for (const equation of equations) if (equation.label) labelCounts.set(equation.label, (labelCounts.get(equation.label) ?? 0) + 1);
  for (const equation of equations) {
    const occurrence = (occurrences.get(equation.latex) ?? 0) + 1;
    occurrences.set(equation.latex, occurrence);
    equation.id = equation.label && labelCounts.get(equation.label) === 1 ? `label:${equation.label}` : `tex:${fnv1aUtf8(equation.latex)}:${occurrence}`;
    if (equation.label && labelCounts.get(equation.label)! > 1) equation.diagnostics.push("Duplicate equation label; exact TeX identity used.");
  }
  return equations;
}

export function makeEquationReference(objectId: string, sourceVersion: string, equation: Equation): ReferenceDraft {
  if (!objectId.trim() || !sourceVersion.trim()) throw new TypeError("An object ID and source version are required.");
  return {object_id: objectId, source_version: sourceVersion,
    locator: {equation_id: equation.id, line_start: equation.lineStart, line_end: equation.lineEnd}, quote: equation.latex};
}
