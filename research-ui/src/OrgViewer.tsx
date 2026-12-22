import {orgPictures,pictureParts} from "./org-workspace/pictures";
import {OrgTable} from './OrgTable';
import React, {useEffect, useLayoutEffect, useMemo, useRef, useState} from "react";
import {extractEquations, makeEquationReference, type Equation} from "./equations";
import {MathDocumentProvider, MathText} from "./math";
import type {SafeMathMacros} from "./math-renderer";
import {aiQuestion, codeSummary, resultLines, resultLabel, headingForLines, parseOrg, type OrgBlock, type OrgHeading} from "./org";
import {parseOrgInline, orgLinkKind, type OrgInlineToken} from "./inline";
import {makeLineReference, makeTextReference, type ReferenceDraft, type SourceLocator} from "./references";

export interface OrgAnnotationRange {lineStart: number; lineEnd: number; heading?: string}
export interface OrgViewerProps {
  text: string; objectId: string; sourceVersion: string; onSelect?: (draft: ReferenceDraft) => void;
  /** Omit to keep the ordinary static source presentation. */
  foldCode?: boolean; foldRevision?: number;
  initialMode?: "rendered" | "source"; className?: string;
  focusLocator?: SourceLocator; focusSourceVersion?: string; macros?: SafeMathMacros;
  onFollowLink?: (target: string) => void;
  previewAsset?: (target: string) => boolean;
  resolveAsset?: (target: string) => Promise<{url: string; label?: string}>;
  onAnnotate?: (draft: ReferenceDraft) => void;
  onAsk?: (draft: ReferenceDraft) => void;
  onSend?: (draft: ReferenceDraft) => void;
  sendDisabled?: boolean;
  selectionReset?: number;
  renderAnnotations?: (range: OrgAnnotationRange) => React.ReactNode;
  onSaveSource?: (text: string, version: string) => Promise<void>;
  /** Optional application editor; source identity and Save/CAS stay with this view/caller. */
  renderSourceEditor?: (props:{value:string;onChange:(text:string)=>void;onSave:()=>void;readOnly:boolean})=>React.ReactNode;
  /** A host Save button may invoke the same version-checked action as Source. */
  saveRef?: React.Ref<() => Promise<void>>;
  editorHasSearch?: boolean;
  onDirtyChange?: (dirty: boolean) => void;
  /** Observe displayed source/draft text; this callback never saves or executes it. */
  onSourceTextChange?: (text: string) => void;
}
type LineRange = {start: number; end: number};
type AssetResolver = NonNullable<OrgViewerProps["resolveAsset"]>;

function safeAssetURL(value: string): string | undefined {
  if (value.startsWith("/") && !value.startsWith("//") && !value.includes("\\") && !/[\x00-\x1f]/.test(value)) return value;
  if (typeof window !== "undefined") {
    try {const url = new URL(value); if (/^https?:$/.test(url.protocol) && url.origin === window.location.origin) return url.href;} catch { /* visible fallback */ }
  }
}
function OrgAsset({target, resolve, onOpen}: {target: string; resolve: AssetResolver; onOpen?: () => void}) {
  const [asset, setAsset] = useState<{url: string; label?: string} | null>(null), [failure, setFailure] = useState("");
  useEffect(() => {
    let live = true; setAsset(null); setFailure("");
    Promise.resolve().then(() => resolve(target)).then(value => {
      const url = safeAssetURL(value.url);
      if (!url) throw new Error("Image resolver returned an unsafe or external URL.");
      if (live) setAsset({...value, url});
    }).catch(error => {if (live) setFailure(error instanceof Error ? error.message : "Image is unavailable.");});
    return () => {live = false;};
  }, [target, resolve]);
  return <span className="wb-org-image-preview">
    {asset && <img src={asset.url} alt={asset.label || target.replace(/^file:/, "")} loading="lazy"/>}
    {failure && <span className="wb-org-notice" role="status">Image unavailable: {failure}</span>}
    {!asset && !failure && <span className="wb-org-notice">Loading workspace image…</span>}
    {onOpen && <button type="button" className="wb-org-link" onClick={event => {event.stopPropagation(); onOpen();}}>Open image: {target.replace(/^file:/, "")}</button>}
  </span>;
}

/** Only text leaves whose visible value is identical to their original slice are mapped. */
function sourcePoint(node: Node, offset: number, root: HTMLElement): number | undefined {
  const element = node.nodeType === Node.ELEMENT_NODE ? node as Element : node.parentElement;
  const leaf = element?.closest<HTMLElement>("[data-wb-text-start]");
  if (leaf && root.contains(leaf)) {
    try {
      const range = leaf.ownerDocument.createRange(); range.selectNodeContents(leaf); range.setEnd(node, offset);
      return +leaf.dataset.wbTextStart! + range.toString().length;
    } catch {return;}
  }
  if (node.nodeType === Node.ELEMENT_NODE) {
    const children = node.childNodes;
    if (offset < children.length) {
      const next = children[offset];
      const first = next.nodeType === Node.ELEMENT_NODE ? (next as Element).matches("[data-wb-text-start]") ? next as Element : (next as Element).querySelector("[data-wb-text-start]") : next.parentElement?.closest("[data-wb-text-start]");
      if (first && root.contains(first)) return +(first as HTMLElement).dataset.wbTextStart!;
    }
    if (offset > 0 && children[offset - 1]) {
      const previous = children[offset - 1];
      const leaves = previous.nodeType === Node.ELEMENT_NODE ? [(previous as Element), ...(previous as Element).querySelectorAll("[data-wb-text-end]")].filter(value => value.matches("[data-wb-text-end]")) : [];
      const last = leaves.at(-1);
      if (last && root.contains(last)) return +(last as HTMLElement).dataset.wbTextEnd!;
    }
  }
}

export function OrgViewer({text, objectId, sourceVersion, foldCode, foldRevision, onSelect, initialMode = "rendered", className = "",
  focusLocator, focusSourceVersion, macros, onFollowLink, previewAsset, resolveAsset, onAnnotate, onAsk, onSend, sendDisabled, selectionReset, renderAnnotations, onSaveSource,renderSourceEditor, saveRef, editorHasSearch, onDirtyChange, onSourceTextChange}: OrgViewerProps) {
  const document = useMemo(() => parseOrg(text), [text]);
  const pictures = useMemo(() => orgPictures(document), [document]);
  // A drawing often arrives several subheadings below the request. Reveal
  // its containing path without opening unrelated branches or archived text.
  const visiblePictures = useMemo(() => {
    const lines = [...pictures.values()].flat().filter(p => p.image).map(p => p.lineStart);
    return lines.filter(n => !document.headings.some(h => h.lineStart < n && h.lineEnd >= n &&
      (/^COMMENT(?:\s|$)/.test(h.title) || h.tags.some(t => /^(archive|noexport)$/i.test(t)))));
  }, [document, pictures]);
  const equations = useMemo(() => extractEquations(text), [text]);
  const [mode, setMode] = useState(initialMode), [query, setQuery] = useState("");
  const [selected, setSelected] = useState<LineRange | null>(null), [notice, setNotice] = useState("");
  const [selectedEquationId, setSelectedEquationId] = useState<string | undefined>();
  const [selectionDraft, setSelectionDraft] = useState<ReferenceDraft | null>(null);
  const [matchIndex, setMatchIndex] = useState(0);
  const [editText, setEditText] = useState(text), [editVersion, setEditVersion] = useState(sourceVersion);
  const [dirty, setDirty] = useState(false), [saving, setSaving] = useState(false);
  const anchor = useRef<number | null>(null), root = useRef<HTMLDivElement>(null), editor = useRef<HTMLTextAreaElement>(null);
  const lastObject = useRef(objectId), priorVersion = useRef(sourceVersion);
  useLayoutEffect(() => {onSourceTextChange?.(mode === "source" && onSaveSource ? editText : text);}, [mode, onSaveSource, editText, text, onSourceTextChange]);
  useEffect(() => {setMatchIndex(0);}, [objectId, sourceVersion]);
  const matches = useMemo(() => query ? document.lines.flatMap((line, index) => line.toLocaleLowerCase().includes(query.toLocaleLowerCase()) ? [index + 1] : []).slice(0, 200) : [], [document, query]);
  const lineOffsets = useMemo(() => {
    const offsets = [0]; for (const match of text.matchAll(/\r\n|\n|\r/g)) offsets.push(match.index! + match[0].length); return offsets;
  }, [text]);
  useEffect(() => {onDirtyChange?.(dirty);}, [dirty, onDirtyChange]);
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange]);
  useEffect(() => {
    if (!dirty) return;
    const protectDraft = (event: BeforeUnloadEvent) => {event.preventDefault(); event.returnValue = "";};
    window.addEventListener("beforeunload", protectDraft);
    return () => window.removeEventListener("beforeunload", protectDraft);
  }, [dirty]);

  const reveal = (locator: SourceLocator) => {
    if (!root.current) return;
    let target: HTMLElement | undefined;
    if (mode === "source" && editor.current && "line_start" in locator && typeof locator.line_start === "number") {
      const start = lineOffsets[locator.line_start - 1] ?? 0;
      const end = lineOffsets[typeof locator.line_end === "number" ? locator.line_end : locator.line_start] ?? text.length;
      editor.current.focus(); editor.current.setSelectionRange(start, end); return;
    }
    if ("equation_id" in locator && locator.equation_id) {
      target = [...root.current.querySelectorAll<HTMLElement>("[data-equation-id]")].find(element => element.dataset.equationId === locator.equation_id);
    }
    if (!target && (mode === "source" || !("equation_id" in locator)) && "line_start" in locator && typeof locator.line_start === "number") {
      target = [...root.current.querySelectorAll<HTMLElement>("[data-source-line]")]
        .filter(element => +(element.dataset.sourceLine ?? 0) <= locator.line_start! && +(element.dataset.lineEnd ?? element.dataset.sourceLine ?? 0) >= locator.line_start!)
        .sort((a, b) => +(a.dataset.lineEnd ?? a.dataset.sourceLine ?? 0) - +(a.dataset.sourceLine ?? 0) - (+(b.dataset.lineEnd ?? b.dataset.sourceLine ?? 0) - +(b.dataset.sourceLine ?? 0)))[0];
    }
    if (!target) {setNotice("Reference is unavailable in this source view."); return;}
    const source = target.querySelector<HTMLDetailsElement>(":scope > details.wb-org-code");
    if (source) source.open = true;
    for (let ancestor = target.parentElement; ancestor && root.current.contains(ancestor); ancestor = ancestor.parentElement) {
      if (ancestor.tagName === "DETAILS") (ancestor as HTMLDetailsElement).open = true;
    }
    root.current.querySelectorAll("[data-reference-target]").forEach(value => value.removeAttribute("data-reference-target"));
    target.setAttribute("data-reference-target", "true"); target.scrollIntoView?.({block: "center"}); setNotice("");
  };
  useEffect(() => {
    const changedObject = lastObject.current !== objectId;
    if (changedObject || priorVersion.current !== sourceVersion) {
      setSelected(null); setSelectedEquationId(undefined); setSelectionDraft(null); anchor.current = null;
      if (!changedObject && dirty && !saving) setNotice("Source changed while you were editing. Your draft is retained; saving requires its original version. Copy it or discard before reloading.");
      else {setEditText(text); setEditVersion(sourceVersion); setDirty(false); setNotice("");}
      if (changedObject) setMode(initialMode);
      lastObject.current = objectId; priorVersion.current = sourceVersion;
    }
  }, [objectId, sourceVersion, text, dirty, saving, initialMode]);
  useLayoutEffect(() => {
    if (selectionReset === undefined) return;
    setSelected(null); setSelectionDraft(null); setSelectedEquationId(undefined); anchor.current = null;
  }, [selectionReset]);
  useEffect(() => {
    if (!focusLocator) return;
    if (focusSourceVersion && focusSourceVersion !== sourceVersion) {setNotice("Reference belongs to another source version."); return;}
    setSelectionDraft(null);
    setSelectedEquationId("equation_id" in focusLocator ? focusLocator.equation_id || undefined : undefined);
    if ("line_start" in focusLocator && typeof focusLocator.line_start === "number") {
      const end = typeof focusLocator.line_end === "number" ? focusLocator.line_end : focusLocator.line_start;
      if (focusLocator.line_start < 1 || end < focusLocator.line_start || end > document.lines.length) {setNotice("Reference source lines are unavailable."); return;}
      setSelected({start: focusLocator.line_start, end});
    }
    reveal(focusLocator);
  }, [focusLocator, focusSourceVersion, sourceVersion, mode, document]);

  const lineDraft = (start: number, end: number) => {
    const first = Math.min(start, end), last = Math.max(start, end), heading = headingForLines(document, first, last);
    return makeLineReference(objectId, sourceVersion, text, first, last, heading?.referenceHeadingId);
  };
  const chooseLines = (start: number, end: number) => {
    setSelected({start: Math.min(start, end), end: Math.max(start, end)}); setSelectedEquationId(undefined); setSelectionDraft(null);
    onSelect?.(lineDraft(start, end));
  };
  const chooseEquation = (equation: Equation) => {
    setSelected({start: equation.lineStart, end: equation.lineEnd}); setSelectedEquationId(equation.id); setSelectionDraft(makeEquationReference(objectId, sourceVersion, equation));
    onSelect?.(makeEquationReference(objectId, sourceVersion, equation));
  };
  const captureSelection = () => {
    if (mode !== "rendered") return;
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !selection.anchorNode || !selection.focusNode || !root.current) return;
    const from = sourcePoint(selection.anchorNode, selection.anchorOffset, root.current), to = sourcePoint(selection.focusNode, selection.focusOffset, root.current);
    if (from !== undefined && to !== undefined && from !== to) {
      const start = Math.min(from, to), end = Math.max(from, to);
      const draft = makeTextReference(objectId, sourceVersion, text, start, end);
      if ("line_start" in draft.locator && typeof draft.locator.line_start === "number") {
        const heading = headingForLines(document, draft.locator.line_start, draft.locator.line_end);
        if (heading?.referenceHeadingId) draft.locator.heading_id = heading.referenceHeadingId;
        setSelected({start: draft.locator.line_start, end: draft.locator.line_end});
      }
      setSelectionDraft(draft); setSelectedEquationId(undefined); setNotice(""); return;
    }
    const element = (node: Node) => (node.nodeType === Node.ELEMENT_NODE ? node as Element : node.parentElement)?.closest<HTMLElement>("[data-source-line]");
    const a = element(selection.anchorNode), b = element(selection.focusNode);
    if (a && b && root.current.contains(a) && root.current.contains(b)) {
      setSelected({start: Math.min(+a.dataset.sourceLine!, +b.dataset.sourceLine!), end: Math.max(+(a.dataset.lineEnd || a.dataset.sourceLine!), +(b.dataset.lineEnd || b.dataset.sourceLine!))});
      setSelectionDraft(null); setNotice("This rendered range has no exact text mapping. Source-line selection is available. Equations use their original TeX.");
    } else if (onAsk || onSend) {
      setSelected(null); setSelectionDraft(null); setSelectedEquationId(undefined);
    }
  };
  const annotate = (start: number, end: number, equation?: Equation) => {
    const draft = equation ? makeEquationReference(objectId, sourceVersion, equation) : lineDraft(start, end);
    setSelected({start, end}); setSelectedEquationId(equation?.id); setSelectionDraft(draft); setNotice(""); onAnnotate?.(draft);
  };
  const doubleClick = (event: React.MouseEvent, start: number, end: number) => {
    if (!onAnnotate || mode !== "rendered") return;
    const target = event.target as Element;
    if (target.closest("[data-wb-annotation],textarea,input,select,a,.wb-org-link,.wb-org-line-action,.wb-org-comment-action,.wb-org-drawer,.wb-org-comment")) return;
    const equationElement = target.closest<HTMLElement>("[data-equation-id]");
    if (!equationElement && target.closest("button")) return;
    event.preventDefault(); event.stopPropagation();
    const equation = equationElement && equations.find(value => value.id === equationElement.dataset.equationId);
    if (event.currentTarget.tagName === "SUMMARY") (event.currentTarget.parentElement as HTMLDetailsElement).open = true;
    annotate(equation ? equation.lineStart : start, equation ? equation.lineEnd : end, equation || undefined);
  };
  const saveSource = async () => {
    if (!onSaveSource || saving || !dirty) return;
    setSaving(true); setNotice("");
    try {await onSaveSource(editText, editVersion); setDirty(false); setNotice("Source saved. Document code was not executed.");}
    catch (error) {setNotice(error instanceof Error ? error.message : "Source could not be saved. Your draft is retained.");}
    finally {setSaving(false);}
  };
  React.useImperativeHandle(saveRef, () => saveSource);
  const stepMatch = (direction: 1 | -1) => {
    if (!matches.length) return;
    const index = direction === 1 ? matchIndex % matches.length
      : ((matchIndex || 1) - 2 + matches.length) % matches.length;
    reveal({line_start: matches[index], line_end: matches[index]});
    setMatchIndex(index + 1);
  };
  const selectedClass = (start: number, end = start) => selected && selected.start <= end && selected.end >= start ? " is-selected" : "";
  const searchClass = (start: number, end = start) => matches.some(line => line >= start && line <= end) ? " is-search-match" : "";
  const lineButton = (start: number, end = start) => onSelect ? <button type="button" className="wb-org-line-action"
    aria-label={`Select source lines ${start}${end !== start ? ` through ${end}` : ""}`}
    onClick={event => {event.stopPropagation(); event.preventDefault(); chooseLines(start, end);}}>L{start}{end !== start ? `–${end}` : ""}</button> : null;
  const passageActions = (start: number, end = start, canSend = true) => {
    const comment = onAnnotate ? <button type="button" className="wb-org-comment-action"
    aria-label={`Add comment on source lines ${start}${end !== start ? ` through ${end}` : ""}`}
    onClick={event => {event.preventDefault(); event.stopPropagation(); annotate(start, end);}}>Comment</button> : null;
    if (!onAsk && !(onSend && canSend)) return comment;
    return <span className="wb-org-passage-actions">{comment}
      {onSend && canSend && <button type="button" className="wb-org-send" data-wb-send="passage" disabled={sendDisabled}
        aria-label={`Send source lines ${start}${end !== start ? ` through ${end}` : ""} to AI`}
        title="Send the source of this passage now, including literal links. No file is attached."
        onClick={event => {event.preventDefault(); event.stopPropagation(); if(event.detail < 2) onSend(lineDraft(start, end));}}>Send to AI</button>}
      {onAsk && <button type="button" className="wb-org-ask" data-wb-ask="passage"
        aria-label={`Ask AI about source lines ${start}${end !== start ? ` through ${end}` : ""}`}
        title="Preview this passage and ask a question"
        onClick={event => {event.preventDefault(); event.stopPropagation(); onAsk(lineDraft(start, end));}}>{onSend ? "Preview…" : "Ask AI"}</button>}
    </span>;
  };
  const slot = (start: number, end: number, heading?: string) => renderAnnotations?.({lineStart: start, lineEnd: end, heading});
  const textLeaf = (value: string, start: number, end: number, key: number) => <span key={key} data-wb-text-start={start} data-wb-text-end={end}>{value}</span>;
  const inlineTokens = (tokens: OrgInlineToken[]): React.ReactNode => tokens.map((token, index) => {
    const value = token.children ? inlineTokens(token.children) : textLeaf(token.value, token.start, token.end, index);
    if (token.kind === "text") return value;
    if (token.kind === "target") return <span key={index} className="wb-org-anchor" data-org-target={token.value} title={`Org target: ${token.value}`} aria-label={`Org target: ${token.value}`}>⌖</span>;
    if (token.kind === "link") {
      const kind = orgLinkKind(token.target!);
      if (kind === "external") return <a key={index} className="wb-org-external-link" href={token.target} target="_blank" rel="noopener noreferrer" onClick={event => event.stopPropagation()}>{value}<span className="wb-sr-only"> (external link)</span></a>;
      if (kind === "unsupported") return <span key={index} className="wb-org-notice" title="Unsupported or unsafe Org link scheme">{value} [unsupported link]</span>;
      if (!onFollowLink) return <span key={index} className="wb-org-unresolved-link" title="Workspace navigation is not connected">{value}</span>;
      const image = /^file:(?!\/\/).+\.(?:png|jpe?g|gif|webp|svg)$/i.test(token.target!) && !token.children;
      return <React.Fragment key={index}>{image && resolveAsset && (!previewAsset || previewAsset(token.target!)) ? <OrgAsset target={token.target!} resolve={resolveAsset} onOpen={() => onFollowLink(token.target!)}/> :
        <a className="wb-org-link" href="#" data-org-link={token.target} onClick={event => {event.preventDefault(); event.stopPropagation(); onFollowLink(token.target!);}}>{value}</a>}</React.Fragment>;
    }
    const tag = token.kind === "bold" ? "strong" : token.kind === "italic" ? "em" : token.kind === "underline" ? "u" : token.kind === "strike" ? "s" : "code";
    return React.createElement(tag, {key: index}, value);
  });
  const richText = (value: string, offset: number) => <MathText text={value} format="org" sourceOffset={offset} onSelectEquation={onSelect || onAnnotate || onAsk || onSend ? chooseEquation : undefined}
    renderText={(plain, start) => inlineTokens(parseOrgInline(plain, start))}/>;
  const renderList = (block: OrgBlock) => {
    type Item = {line: number; indent: number; ordered: boolean; ordinal?: number; text: string; offset: number; children: Item[]};
    const items: Item[] = [], stack: Item[] = [];
    block.raw.split(/\r\n|\r|\n/).forEach((line, index) => {
      const match = line.match(/^(\s*)([-+]|\d+[.)])\s+(.*)$/);
      if (!match) {
        const prior = stack.at(-1); if (prior) {prior.text = text.slice(prior.offset, lineOffsets[block.lineStart + index - 1] + line.length);}
        return;
      }
      const item: Item = {line: block.lineStart + index, indent: match[1].replace(/\t/g, "    ").length, ordered: /^\d/.test(match[2]), ordinal: parseInt(match[2]), text: match[3], offset: lineOffsets[block.lineStart + index - 1] + line.indexOf(match[3], match[1].length + match[2].length), children: []};
      while (stack.length && stack.at(-1)!.indent >= item.indent) stack.pop();
      (stack.length ? stack.at(-1)!.children : items).push(item); stack.push(item);
    });
    const renderItems = (values: Item[]): React.ReactNode => {
      const groups: Item[][] = [];
      for (const item of values) {if (!groups.length || groups.at(-1)![0].ordered !== item.ordered) groups.push([]); groups.at(-1)!.push(item);}
      return groups.map((group, i) => React.createElement(group[0].ordered ? "ol" : "ul", {key: i, ...(group[0].ordered && group[0].ordinal ? {start: group[0].ordinal} : {})}, group.map(item => {
        const checkbox = item.text.match(/^\[([ Xx-])\]\s*/);
        const offset = item.offset + (checkbox?.[0].length || 0), value = checkbox ? item.text.slice(checkbox[0].length) : item.text;
        return <li key={item.line} data-source-line={item.line} data-line-end={item.line}>{checkbox && <input type="checkbox" disabled checked={/X/i.test(checkbox[1])} aria-label={checkbox[1] === "-" ? "Partially complete Org item" : "Org item checkbox"}/>} {richText(value, offset)}{item.children.length > 0 && renderItems(item.children)}</li>;
      })));
    };
    return <div className="wb-org-list">{renderItems(items)}</div>;
  };
  const renderBlock = (block: OrgBlock): React.ReactNode => {
    let content: React.ReactNode;
    const output = resultLines(document, block);
    const spans = pictures.get(block);
    if (spans) {
      const parts=pictureParts((output?.text ?? block.raw).split(/\r\n?|\n/),block.lineStart,spans);
      const heading=headingForLines(document,block.lineStart,block.lineEnd);
      if (!parts.length) return <React.Fragment key={block.lineStart}>{slot(block.lineStart,block.lineEnd,heading?.title)}</React.Fragment>;
      content=<>{parts.map(part=>part.image ?
        <span key={part.lineStart} className="wb-org-image-preview wb-embedded-figure">
          <img alt={part.image.alt} src={part.image.src} loading="lazy"
            onError={e=>{e.currentTarget.alt="Image unavailable. Check the original source.";}}/>
        </span> : output ? <pre className="wb-org-result" key={part.lineStart}>{part.text}</pre> :
        <div className="wb-org-prose" key={part.lineStart}>{richText(part.text!,lineOffsets[part.lineStart-1])}</div>)}
        {output?.pictures.map((line,i)=><div key={i}>{richText(line,lineOffsets[output.start+i-1])}</div>)}</>;
    } else if (aiQuestion(block)) content = <div className="wb-org-question"><span className="wb-org-language">AI question</span><pre>{block.body}</pre></div>;
    else if (output) content = <><pre className="wb-org-result">{output.text}</pre>
      {output.pictures.map((line, i) => <div key={i}>{richText(line, lineOffsets[output.start+i-1])}</div>)}</>;
    else if (block.kind === "source") content = <div><span className="wb-org-language">{block.language} · source only</span><pre><code>{block.body}</code></pre></div>;
    else if (block.kind === "comment") content = <details className="wb-org-comment"><summary>{/^# wb-result [a-f0-9]{64}$/.test(block.raw) ? "Result checksum" : "Org comment · inert source"}</summary><pre>{block.raw}</pre></details>;
    else if (block.kind === "quote") content = <blockquote>{richText(block.body || "", lineOffsets[block.lineStart] || block.startOffset)}</blockquote>;
    else if (block.kind === "drawer") content = <details className="wb-org-drawer"><summary>{block.drawerName}</summary><pre>{block.raw}</pre></details>;
    else if (block.kind === "table") {
      const rows = block.rows!.filter(row => !row.separator), header = block.rows!.findIndex(row => row.separator) === 1;
      content = <OrgTable key={objectId+':'+sourceVersion+':'+block.lineStart} rows={rows} header={header} renderCell={richText}/>;
    } else if (block.kind === "keyword") {
      const directive = block.raw.match(/^\s*#\+(TITLE|SUBTITLE|CAPTION):\s*(.*)$/i);
      const result = block.raw.match(/^#\+RESULTS:\s*(.*?)\s*$/i);
      content = result ? <strong>{resultLabel(document, block.lineStart)}{result[1] && " · " + result[1]}</strong> : directive ? <div className={`wb-org-${directive[1].toLowerCase()}`}>{richText(directive[2], block.startOffset + block.raw.indexOf(directive[2], block.raw.indexOf(":")))}</div> : <code className="wb-org-keyword">{block.raw}</code>;
    } else if (block.kind === "rule") content = <hr/>;
    else if (block.kind === "list") content = renderList(block);
    else content = <div className="wb-org-prose">{richText(block.raw, block.startOffset)}</div>;
    const heading = headingForLines(document, block.lineStart, block.lineEnd);
    const summary = spans || foldCode === undefined ? null : codeSummary(document, block);
    const controls = <>{lineButton(block.lineStart, block.lineEnd)}{passageActions(block.lineStart, block.lineEnd, !spans && !["comment", "drawer", "rule"].includes(block.kind))}</>;
    return <React.Fragment key={block.lineStart}><div data-source-line={block.lineStart} data-line-end={block.lineEnd}
      className={`wb-org-block wb-org-${block.kind}${selectedClass(block.lineStart, block.lineEnd)}${searchClass(block.lineStart, block.lineEnd)}`}
      onDoubleClick={event => doubleClick(event, block.lineStart, block.lineEnd)}>
      {summary ? <details className="wb-org-code" open={!foldCode} key={objectId + "/" + foldRevision}
        data-from={block.startOffset} data-to={block.endOffset}>
        <summary onDoubleClick={e=>e.stopPropagation()}>{summary.label}</summary>
        {controls}<pre><code>{block.body}</code></pre>
      </details> : <>{controls}{content}</>}</div>
      {slot(block.lineStart, block.lineEnd, heading?.title)}</React.Fragment>;
  };
  const renderHeading = (heading: OrgHeading): React.ReactNode => {
    const original = document.lines[heading.lineStart - 1], titleOffset = lineOffsets[heading.lineStart - 1] + Math.max(0, original.indexOf(heading.title));
    // Expose the paired question and return link even at depth three or greater.
    const dialogue = /^wb-q-[a-f0-9-]{36}$/.test(heading.id) ||
      heading.blocks.some(b => b.kind === "paragraph" && /^\[\[file:.*\.answer-[a-f0-9-]{36}\.org::#wb-a-/.test(b.raw));
    return <details key={heading.lineStart} className={`wb-org-section${selectedClass(heading.lineStart, heading.lineStart)}`} open={heading.level <= 2 || dialogue || visiblePictures.some(n => heading.lineStart < n && heading.lineEnd >= n)}
      data-source-line={heading.lineStart} data-line-end={heading.lineEnd} data-heading-id={heading.id}>
      <summary data-source-line={heading.lineStart} data-line-end={heading.lineStart} onDoubleClick={event => doubleClick(event, heading.lineStart, heading.lineStart)}>
        <span className="wb-org-heading" role="heading" aria-level={Math.min(heading.level, 6)}>
          {heading.todo && <span className={`wb-org-todo ${/^(DONE|CANCELLED|CANCELED)$/.test(heading.todo) ? "is-done" : ""}`}>{heading.todo}</span>}
          {richText(heading.title, titleOffset)}{heading.tags.length > 0 && <small className="wb-org-tags">{heading.tags.join(" · ")}</small>}
        </span>{lineButton(heading.lineStart, heading.lineEnd)}{passageActions(heading.lineStart, heading.lineStart)}</summary>
      <div className="wb-org-section-body">{slot(heading.lineStart, heading.lineStart, heading.title)}{heading.blocks.map(renderBlock)}{heading.children.map(renderHeading)}</div>
    </details>;
  };

  return <div ref={root} className={`wb-org ${className}`} onPointerUp={captureSelection} onKeyUp={event => {if (event.key.startsWith("Arrow") || event.key === "Shift") captureSelection();}}
    onCopy={event => {
      // Native textareas already copy plain text. Read-only source selections
      // map to original offsets so gutters and synthetic blank-line glyphs stay out.
      if (mode !== "source" || onSaveSource || !root.current) return;
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed || !selection.anchorNode || !selection.focusNode) return;
      const from = sourcePoint(selection.anchorNode, selection.anchorOffset, root.current), to = sourcePoint(selection.focusNode, selection.focusOffset, root.current);
      if (from === undefined || to === undefined) return;
      event.preventDefault(); event.clipboardData.clearData(); event.clipboardData.setData("text/plain", text.slice(Math.min(from, to), Math.max(from, to)));
    }}
    onKeyDown={event => {if (mode === "rendered" && onAnnotate && selected && (event.ctrlKey || event.metaKey) && event.altKey && event.key.toLowerCase() === "m") {event.preventDefault(); onAnnotate(selectionDraft || lineDraft(selected.start, selected.end));}}} data-source-version={sourceVersion}>
    <div className="wb-org-toolbar">
      <div role="tablist" aria-label="Document view"><button type="button" role="tab" aria-selected={mode === "rendered"} onClick={() => {if (dirty) setNotice("Save or discard your source changes before switching to Read."); else setMode("rendered");}}>Read</button>
        <button type="button" role="tab" aria-selected={mode === "source"} onClick={() => setMode("source")}>Source</button></div>
      {mode === "rendered" && document.headings.length > 1 && <select aria-label="Jump to heading" value=""
        onChange={event => {
          const line = Number(event.target.value);
          if (line) reveal({line_start: line, line_end: line});
        }}>
        <option value="">Headings</option>
        {document.headings.map(heading => <option key={heading.lineStart} value={heading.lineStart}>
          {"· ".repeat(Math.min(heading.level - 1, 6))}{heading.title}
        </option>)}
      </select>}
      {!(mode === "source" && onSaveSource && renderSourceEditor && editorHasSearch) && <>
        <input type="search" aria-label="Search document" placeholder="Find in source" value={query}
          onChange={event => {setQuery(event.target.value); setMatchIndex(0);}}
          onKeyDown={event => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              event.preventDefault(); stepMatch(event.shiftKey ? -1 : 1);
            }
          }}/>
        {query && <span className="wb-org-search-state" role="status">{matches.length ?
          <>{matchIndex || "–"} / {matches.length}{matches.length === 200 ? "+" : ""}
            <button type="button" aria-label="Previous search match" onClick={()=>stepMatch(-1)}>Previous</button>
            <button type="button" aria-label="Next search match" onClick={()=>stepMatch(1)}>Next</button></> : "No matching lines"}</span>}
      </>}
      {selected && onSelect && <button type="button" className="wb-org-use-selection" onClick={() => selectionDraft ? onSelect(selectionDraft) : chooseLines(selected.start, selected.end)}>{selectionDraft?.locator && "text_start" in selectionDraft.locator ? "Use selected text" : `Use lines ${selected.start}${selected.end !== selected.start ? `–${selected.end}` : ""}`}</button>}
      {mode === "rendered" && selected && onAnnotate && <button type="button" className="wb-org-add-selection" title="Ctrl/Cmd Alt M" onClick={() => onAnnotate(selectionDraft || lineDraft(selected.start, selected.end))}>Add Comment</button>}
      {mode === "rendered" && selected && onSend && selectionDraft &&
        ("text_start" in selectionDraft.locator || "equation_id" in selectionDraft.locator) &&
        <button type="button" className="wb-org-send" data-wb-send="selection" disabled={sendDisabled}
          title="Send the selected text or the original TeX now"
          onClick={event => {if(event.detail < 2) onSend(selectionDraft);}}>Send selection to AI</button>}
      {mode === "rendered" && selected && onAsk && <button type="button" className="wb-org-ask" data-wb-ask="selection"
        onClick={() => onAsk(selectionDraft || lineDraft(selected.start, selected.end))}>
        {selectionDraft && ("text_start" in selectionDraft.locator || "equation_id" in selectionDraft.locator) ? (onSend ? "Preview selection…" : "Ask AI about selection") : `Ask AI about lines ${selected.start}${selected.end !== selected.start ? `–${selected.end}` : ""}`}
      </button>}
    </div>
    {notice && <p className="wb-org-notice" role="status">{notice}</p>}
    {document.warnings.length > 0 && <details className="wb-org-warnings"><summary>Reader notes ({document.warnings.length})</summary><ul>{document.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></details>}
    {mode === "source" && onSaveSource ? <div className="wb-org-editor">
      <p className="wb-org-notice">Authorized source editing · code and Babel blocks are never executed. Save uses the original source version.</p>
      {renderSourceEditor?renderSourceEditor({value:editText,onChange:value=>{setEditText(value);setDirty(value!==text);},onSave:()=>void saveSource(),readOnly:saving}):<textarea ref={editor} aria-label="Edit Org source" value={editText} spellCheck={false} onChange={event => {setEditText(event.target.value); setDirty(event.target.value !== text);}}
        onKeyDown={event => {if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {event.preventDefault(); void saveSource();}}}/>}
      <div className="wb-org-editor-actions"><button type="button" disabled={!dirty || saving} onClick={() => void saveSource()}>{saving ? "Saving…" : "Save source"}</button>
        <button type="button" disabled={saving} onClick={() => {setEditText(text); setEditVersion(sourceVersion); setDirty(false); setNotice("Source draft discarded.");}}>Discard changes</button>
        <small>{dirty ? "Unsaved source changes" : "Source unchanged"} · Ctrl/Cmd Enter saves</small></div>
    </div> : document.lines.length === 0 ? <p className="wb-org-empty">Empty source.</p> : mode === "source" ? <div className="wb-org-source-lines">
      {document.lines.map((line, index) => <div key={index} data-source-line={index + 1} data-line-end={index + 1}
        className={`wb-org-source-line${selectedClass(index + 1)}${searchClass(index + 1)}`}>
        <button type="button" className="wb-org-source-number" disabled={!onSelect} aria-label={`Select source line ${index + 1}`}
          onClick={event => {const start = event.shiftKey && anchor.current ? anchor.current : index + 1; if (!event.shiftKey) anchor.current = index + 1; chooseLines(start, index + 1);}}>{index + 1}</button>
        <code data-wb-text-start={lineOffsets[index]} data-wb-text-end={lineOffsets[index] + line.length}>{line}</code></div>)}
    </div> : <MathDocumentProvider equations={equations} macros={macros} selectedEquationId={selectedEquationId}>
      <div className="wb-org-rendered">{document.preamble.map(renderBlock)}{document.sections.map(renderHeading)}</div>
    </MathDocumentProvider>}
  </div>;
}
