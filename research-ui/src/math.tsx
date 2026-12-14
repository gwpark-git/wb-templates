import React, {createContext, useContext, useMemo} from "react";
import {extractEquations, type Equation, type MathSourceFormat} from "./equations";
import {renderMathDocument, type RenderedEquation, type SafeMathMacros, type SafeSvgNode} from "./math-renderer";

const MathContext = createContext<{equations: Equation[]; rendered: Map<string, RenderedEquation>; selectedEquationId?: string} | null>(null);

export function MathDocumentProvider({equations, macros = {}, children, selectedEquationId}: {equations: Equation[]; macros?: SafeMathMacros; children: React.ReactNode; selectedEquationId?: string}) {
  const macroKey = JSON.stringify(macros);
  const rendered = useMemo(() => renderMathDocument(equations, macros), [equations, macroKey]);
  return <MathContext.Provider value={{equations, rendered, selectedEquationId}}>{children}</MathContext.Provider>;
}

const attributeNames: Record<string, string> = {"class": "className", "xlink:href": "xlinkHref", "xmlns:xlink": "xmlnsXlink",
  "stroke-width": "strokeWidth", "clip-path": "clipPath", "font-size": "fontSize", "font-family": "fontFamily", "text-anchor": "textAnchor"};
function svgElement(node: SafeSvgNode | string, key: string | number): React.ReactNode {
  if (typeof node === "string") return node;
  const props: Record<string, string | number> = {key};
  for (const [name, value] of Object.entries(node.attributes)) props[attributeNames[name] ?? name] = value;
  return React.createElement(node.tag, props, ...node.children.map((child, index) => svgElement(child, index)));
}

export interface MathViewProps {
  equation: Equation; onSelect?: (equation: Equation) => void; macros?: SafeMathMacros; className?: string;
}
export function MathView({equation, onSelect, macros = {}, className = ""}: MathViewProps) {
  const context = useContext(MathContext);
  const macroKey = JSON.stringify(macros);
  const rendered = useMemo(() => context?.rendered.get(equation.id) ?? renderMathDocument([equation], macros).get(equation.id)!,
    [context, equation, macroKey]);
  const select = (event: React.SyntheticEvent) => {if (onSelect) {event.stopPropagation(); onSelect(equation);}};
  return <span className={`wb-math ${equation.display ? "wb-math-display" : "wb-math-inline"} ${context?.selectedEquationId === equation.id ? "is-selected-equation" : ""} ${className}`}
    data-equation-id={equation.id} data-source-line={equation.lineStart} data-line-end={equation.lineEnd}
    role={onSelect ? "button" : "math"} tabIndex={onSelect ? 0 : undefined}
    aria-label={onSelect ? `Select equation: ${equation.latex}` : equation.latex}
    onClick={select} onKeyDown={event => {if (onSelect && event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {event.preventDefault(); select(event);}}}>
    {rendered.tree ? <span className="wb-math-svg" aria-hidden="true">{svgElement(rendered.tree, equation.id)}</span>
      : <code className="wb-math-fallback">{equation.latex}</code>}
    <span className="wb-sr-only">{equation.latex}</span>
    {rendered.diagnostics.length > 0 && <details className="wb-math-diagnostics" onClick={event => event.stopPropagation()}>
      <summary>Math diagnostics</summary><ul>{rendered.diagnostics.map((diagnostic, index) => <li key={index}>{diagnostic}</li>)}</ul>
    </details>}
  </span>;
}

export interface MathTextProps {
  text: string; format?: MathSourceFormat; onSelectEquation?: (equation: Equation) => void;
  macros?: SafeMathMacros; sourceOffset?: number; className?: string;
  renderText?: (value: string, sourceOffset: number) => React.ReactNode;
}
function MathTextContent({text, format = "text", onSelectEquation, sourceOffset = 0, className = "", renderText}: MathTextProps) {
  const context = useContext(MathContext);
  const equations = useMemo(() => extractEquations(text, {format}), [text, format]);
  const pieces: React.ReactNode[] = [];
  let offset = 0;
  for (const local of equations) {
    pieces.push(renderText ? <React.Fragment key={`text-${offset}`}>{renderText(text.slice(offset, local.startOffset), sourceOffset + offset)}</React.Fragment> : text.slice(offset, local.startOffset));
    const equation = context?.equations.find(value => value.startOffset === sourceOffset + local.startOffset && value.source === local.source) ?? local;
    pieces.push(<MathView key={local.startOffset} equation={equation} onSelect={onSelectEquation}/>);
    offset = local.endOffset;
  }
  pieces.push(renderText ? <React.Fragment key={`text-${offset}`}>{renderText(text.slice(offset), sourceOffset + offset)}</React.Fragment> : text.slice(offset));
  return <span className={`wb-math-text ${className}`}>{pieces}</span>;
}
export function MathText(props: MathTextProps) {
  const existing = useContext(MathContext);
  const equations = useMemo(() => extractEquations(props.text, {format: props.format ?? "text"}), [props.text, props.format]);
  if (existing) return <MathTextContent {...props}/>;
  return <MathDocumentProvider equations={equations} macros={props.macros}><MathTextContent {...props}/></MathDocumentProvider>;
}
