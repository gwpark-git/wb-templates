/** Source-bound context drafts. Backend authorization/version checks remain authoritative. */
export type LineLocator = {line_start: number; line_end: number; heading_id?: string; equation_id?: string; text_start?: number; text_end?: number};
export type SourceLocator = LineLocator | {slide_id: string} | {region: {x: number; y: number; width: number; height: number}} | Record<string, never>;
export interface ReferenceDraft {object_id: string; source_version: string; locator: SourceLocator; quote?: string}

export function sourceLines(text: string): string[] {
  if (!text) return [];
  const lines = text.split(/\r\n|\n|\r/);
  if (/(?:\r\n|\n|\r)$/.test(text)) lines.pop();
  return lines;
}

function identity(objectId: string, sourceVersion: string): void {
  if (!objectId.trim() || !sourceVersion.trim()) throw new TypeError("An object ID and source version are required.");
}

export function makeObjectReference(objectId: string, sourceVersion: string): ReferenceDraft {
  identity(objectId, sourceVersion);
  return {object_id: objectId, source_version: sourceVersion, locator: {}};
}

export function makeLineReference(objectId: string, sourceVersion: string, text: string, lineStart: number, lineEnd: number, headingId?: string): ReferenceDraft {
  identity(objectId, sourceVersion);
  const lines = sourceLines(text);
  if (!Number.isInteger(lineStart) || !Number.isInteger(lineEnd) || lineStart < 1 || lineEnd < lineStart || lineEnd > lines.length) {
    throw new RangeError("Select an existing ordered source-line range.");
  }
  return {object_id: objectId, source_version: sourceVersion,
    locator: {line_start: lineStart, line_end: lineEnd, ...(headingId ? {heading_id: headingId} : {})},
    quote: lines.slice(lineStart - 1, lineEnd).join("\n")};
}

export function makeSlideReference(objectId: string, sourceVersion: string, slideId: string): ReferenceDraft {
  identity(objectId, sourceVersion);
  if (!slideId || slideId.length > 160 || /[\x00-\x1f]/.test(slideId)) throw new TypeError("A slide ID is required.");
  return {object_id: objectId, source_version: sourceVersion, locator: {slide_id: slideId}};
}

/** DOM/source offsets are UTF16; persistent text positions use LF Unicode code points. */
export function makeTextReference(objectId: string, sourceVersion: string, text: string, start: number, end: number, headingId?: string): ReferenceDraft {
  identity(objectId, sourceVersion);
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start || end > text.length) {
    throw new RangeError("Select an existing ordered source-text range.");
  }
  const canonical = (value: string) => value.replace(/\r\n|\r/g, "\n");
  const prefix = canonical(text.slice(0, start)), selected = canonical(text.slice(start, end));
  const textStart = [...prefix].length, textEnd = textStart + [...selected].length;
  const lineStart = prefix.split("\n").length;
  // The exclusive end can be the next line's start; its LF belongs to the prior line.
  const lineEnd = Math.min(sourceLines(text).length, (prefix + selected).slice(0, -1).split("\n").length);
  return {object_id: objectId, source_version: sourceVersion, locator: {
    line_start: lineStart, line_end: Math.max(lineStart, lineEnd), text_start: textStart, text_end: textEnd,
    ...(headingId ? {heading_id: headingId} : {})}, quote: selected};
}

export const REFERENCE_DRAG_TYPE = "application/x-wb-reference-ids";
function validIds(ids: unknown): ids is string[] {
  return Array.isArray(ids) && ids.length <= 128 && ids.every(id => typeof id === "string" && id.length > 0 && id.length <= 160 && !/[\x00-\x1f]/.test(id));
}
export function mergeReferenceIds(existing: string[], incoming: string[]): string[] {
  if (!validIds(existing) || !validIds(incoming)) throw new TypeError("Reference IDs must be bounded opaque strings.");
  const merged = [...new Set([...existing, ...incoming])];
  if (merged.length > 128) throw new RangeError("Too many reference IDs in one selection.");
  return merged;
}
export function writeReferenceDrag(transfer: Pick<DataTransfer, "setData">, ids: string[]): void {
  transfer.setData(REFERENCE_DRAG_TYPE, JSON.stringify(mergeReferenceIds([], ids)));
}
export function readReferenceDrag(transfer: Pick<DataTransfer, "getData">): string[] {
  try {
    const raw = transfer.getData(REFERENCE_DRAG_TYPE);
    if (raw.length > 22000) return [];
    const value: unknown = JSON.parse(raw);
    return validIds(value) ? [...new Set(value)] : [];
  } catch {return [];}
}
