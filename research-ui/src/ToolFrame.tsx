import React, {type ReactNode} from "react";
import {OrgViewer, type OrgAnnotationRange, type OrgViewerProps} from "./OrgViewer";
import type {ReferenceDraft} from "./references";

/** Content composition only. The host owns focus, persistence and every action. */
export interface ToolFrameProps {
  title: ReactNode;
  actions?: ReactNode;
  notice?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  toolbarClassName?: string;
}

export function ToolFrame({title, actions, notice, footer, children, toolbarClassName}: ToolFrameProps) {
  return <>
    <div className={toolbarClassName || "wb-tool-bar"}><span>{title}</span>{actions}</div>
    {notice}
    {children}
    {footer}
  </>;
}

export type CommentMode = "all" | "unresolved" | "markers" | "hidden";
export interface OrgToolFrameProps extends Omit<OrgViewerProps, "renderAnnotations"> {
  caption: ReactNode;
  commands?: ReactNode;
  notices?: ReactNode;
  footer?: ReactNode;
  toolbarClassName?: string;
  annotationMode?: CommentMode;
  onModeChange?: (mode: CommentMode) => void;
  /** A host can supply a discussion UI without handing over its store. */
  commentsAt?: (range: OrgAnnotationRange) => ReactNode[];
  composer?: {reference: ReferenceDraft; content: ReactNode};
  annotationClassName?: string;
}

/** Never silently move a pending comment to a newer edition. */
export function atPassage(ref: ReferenceDraft, objectId: string, version: string, range: OrgAnnotationRange) {
  const pos = ref.locator;
  return ref.object_id === objectId && ref.source_version === version && "line_start" in pos &&
    typeof pos.line_start === "number" && pos.line_start >= range.lineStart && pos.line_start <= range.lineEnd;
}

export function OrgToolFrame({caption, commands, notices, footer, toolbarClassName, annotationMode, onModeChange,
  commentsAt, composer, annotationClassName, ...view}: OrgToolFrameProps) {
  const current = composer && composer.reference.object_id === view.objectId &&
    composer.reference.source_version === view.sourceVersion;
  const actions = <>{commands}
    {onModeChange && <label>Annotations<select aria-label="Inline comment display" value={annotationMode ?? "all"}
      onChange={event => onModeChange(event.target.value as CommentMode)}>
      <option value="all">All comments</option><option value="unresolved">Unresolved comments</option>
      <option value="markers">Markers only</option><option value="hidden">Hide comments</option>
    </select></label>}
  </>;
  return <ToolFrame title={caption} actions={actions} toolbarClassName={toolbarClassName}
    notice={notices} footer={footer}>
    <OrgViewer {...view} renderAnnotations={range => {
      const comments = annotationMode === "hidden" ? [] : commentsAt?.(range) || [];
      const editing = composer && atPassage(composer.reference, view.objectId, view.sourceVersion, range);
      if (!comments.length && !editing) return null;
      return <div className={annotationClassName || "wb-tool-discussion"}
        data-annotation-start={range.lineStart} data-annotation-end={range.lineEnd}>
        {comments.length > 1 && <small className="org-discussion-label">Discussion · {comments.length} comments · oldest first</small>}
        {comments}{editing && composer?.content}
      </div>;
    }}/>
    {composer && !current && <section role="status"><p>Source changed. Review the original passage before saving.</p>
      {composer.content}</section>}
  </ToolFrame>;
}
