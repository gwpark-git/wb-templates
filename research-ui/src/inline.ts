/** Independently written bounded Org inline syntax; all values remain escaped data. */
export interface OrgInlineToken {
  kind: "text" | "link" | "bold" | "italic" | "underline" | "strike" | "code" | "verbatim" | "target";
  value: string; start: number; end: number; target?: string; children?: OrgInlineToken[];
}

export function parseOrgInline(text: string, sourceOffset = 0, depth = 0): OrgInlineToken[] {
  if (depth > 6 || text.length > 100000) return [{kind: "text", value: text, start: sourceOffset, end: sourceOffset + text.length}];
  const tokens: OrgInlineToken[] = [];
  let cursor = 0, plain = 0, budget = 20000;
  const pushText = (end: number) => {
    if (end > plain) tokens.push({kind: "text", value: text.slice(plain, end), start: sourceOffset + plain, end: sourceOffset + end});
  };
  while (cursor < text.length && budget-- > 0) {
    if (text[cursor] === "\\") {cursor += 2; continue;}
    if (text.startsWith("[[", cursor)) {
      const close = text.indexOf("]]", cursor + 2);
      if (close >= 0) {
        const inner = text.slice(cursor + 2, close), split = inner.indexOf("][");
        const target = split < 0 ? inner : inner.slice(0, split);
        if (target && !/[\r\n]/.test(target)) {
          pushText(cursor);
          const start = cursor + 2 + (split < 0 ? 0 : split + 2), value = split < 0 ? target : inner.slice(split + 2);
          tokens.push({kind: "link", target, value, start: sourceOffset + start, end: sourceOffset + start + value.length,
            children: split < 0 ? undefined : parseOrgInline(value, sourceOffset + start, depth + 1)});
          cursor = close + 2; plain = cursor; continue;
        }
      }
    }
    if (text.startsWith("<<", cursor) && !text.startsWith("<<<", cursor)) {
      const close = text.indexOf(">>", cursor + 2), value = close >= 0 ? text.slice(cursor + 2, close) : "";
      if (value && !/[<>\r\n]/.test(value)) {
        pushText(cursor); tokens.push({kind: "target", value, start: sourceOffset + cursor, end: sourceOffset + close + 2});
        cursor = close + 2; plain = cursor; continue;
      }
    }
    const marker = text[cursor];
    const kinds: Record<string, OrgInlineToken["kind"]> = {"*": "bold", "/": "italic", "_": "underline", "+": "strike", "=": "code", "~": "verbatim"};
    const kind = kinds[marker];
    const before = cursor === 0 || /[\s([{'"–—-]/.test(text[cursor - 1]);
    if (kind && before && cursor + 1 < text.length && !/\s/.test(text[cursor + 1])) {
      let close = text.indexOf(marker, cursor + 2);
      while (close >= 0) {
        if (budget-- <= 0) {close = -1; break;}
        const after = close + 1 === text.length || /[\s.,;:!?\])}'"–—-]/.test(text[close + 1]);
        if (after && !/\s/.test(text[close - 1]) && text[close - 1] !== "\\" && !text.slice(cursor + 1, close).includes("\n\n")) break;
        close = text.indexOf(marker, close + 1);
      }
      if (close >= 0) {
        pushText(cursor); const value = text.slice(cursor + 1, close);
        tokens.push({kind, value, start: sourceOffset + cursor + 1, end: sourceOffset + close,
          ...(kind === "code" || kind === "verbatim" ? {} : {children: parseOrgInline(value, sourceOffset + cursor + 1, depth + 1)})});
        cursor = close + 1; plain = cursor; continue;
      }
    }
    cursor++;
  }
  pushText(text.length);
  return tokens;
}

export function orgLinkKind(target: string): "external" | "workspace" | "unsupported" {
  if (/^(https?:\/\/|mailto:)/i.test(target)) return "external";
  if (/^(file:(?!\/\/)|id:|#|\*)/i.test(target) || !/^[A-Za-z][A-Za-z0-9+.-]*:/.test(target) && !target.startsWith("//")) return "workspace";
  return "unsupported";
}
