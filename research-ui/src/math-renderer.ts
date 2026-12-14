/** Pinned local MathJax SVG -> an inert allowlisted tree, never HTML injection. */
import {mathjax} from "mathjax-full/js/mathjax.js";
import {TeX} from "mathjax-full/js/input/tex.js";
import {SVG} from "mathjax-full/js/output/svg.js";
import {liteAdaptor} from "mathjax-full/js/adaptors/liteAdaptor.js";
import {RegisterHTMLHandler} from "mathjax-full/js/handlers/html.js";
import type {LiteElement, LiteNode} from "mathjax-full/js/adaptors/lite/Element.js";
import "mathjax-full/js/input/tex/ams/AmsConfiguration.js";
import "mathjax-full/js/input/tex/configmacros/ConfigMacrosConfiguration.js";
import "mathjax-full/js/input/tex/noundefined/NoUndefinedConfiguration.js";
import defaultConfig from "../math-config.json";
import type {Equation} from "./equations";

export type SafeMathMacros = Record<string, string | [string, number]>;
export interface SafeSvgNode {tag: string; attributes: Record<string, string>; children: Array<SafeSvgNode | string>}
export interface RenderedEquation {id: string; tree: SafeSvgNode | null; diagnostics: string[]}
export const DEFAULT_MATH_CONFIG = defaultConfig;
const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);
const unsafeName = /^(?:require|autoload|href|url|style|class|cssId|html[A-Za-z]*|includegraphics|input|include|write|openout|read|def|gdef|edef|xdef|let|futurelet|csname|catcode|newcommand|renewcommand|providecommand)$/;
function texCommands(text: string): string[] {
  const commands: string[] = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "%") {while (i < text.length && !/[\r\n]/.test(text[i])) i++; continue;}
    if (text[i] !== "\\") continue;
    const command = text.slice(i + 1).match(/^[A-Za-z]+/);
    if (command) {commands.push(command[0]); i += command[0].length;}
    else i++; // Escaped punctuation and \\ row separators are not letter commands.
  }
  return commands;
}
const hasUnsafeCommand = (text: string) => texCommands(text).some(name => unsafeName.test(name));

export function validateMathMacros(macros: SafeMathMacros = {}): SafeMathMacros {
  if (!macros || typeof macros !== "object" || Array.isArray(macros) || Object.keys(macros).length > 32) throw new TypeError("At most 32 explicit math macros are supported.");
  const normalized: SafeMathMacros = {};
  for (const name of Object.keys(macros).sort()) {
    const value = macros[name];
    const definition = typeof value === "string" ? value : Array.isArray(value) ? value[0] : null;
    const argumentsCount = typeof value === "string" ? 0 : Array.isArray(value) ? value[1] : -1;
    if (!/^[A-Za-z][A-Za-z0-9]{0,31}$/.test(name) || unsafeName.test(name) || typeof definition !== "string"
        || definition.length > 512 || !Number.isInteger(argumentsCount) || argumentsCount < 0 || argumentsCount > 4
        || hasUnsafeCommand(definition) || [...definition.matchAll(/#([1-9])/g)].some(match => +match[1] > argumentsCount)) {
      throw new TypeError("Math macro configuration violates the bounded safe definition contract.");
    }
    normalized[name] = typeof value === "string" ? definition : [definition, argumentsCount];
  }
  const visiting = new Set<string>(), visited = new Set<string>();
  const visit = (name: string) => {
    if (visiting.has(name)) throw new TypeError("Recursive math macro configuration is not supported.");
    if (visited.has(name)) return;
    visiting.add(name);
    const value = normalized[name], definition = typeof value === "string" ? value : value[0];
    for (const command of texCommands(definition)) if (Object.hasOwn(normalized, command)) visit(command);
    visiting.delete(name); visited.add(name);
  };
  for (const name of Object.keys(normalized)) visit(name);
  return normalized;
}

export function resolvedMathConfig(macros: SafeMathMacros = {}) {
  return {...DEFAULT_MATH_CONFIG, macros: validateMathMacros(macros)};
}

const tags = new Set(["svg", "g", "path", "defs", "use", "text", "tspan", "rect", "line", "polyline", "polygon", "circle", "ellipse", "a", "title", "desc", "clipPath"]);
const attributes = new Set(["xmlns", "xmlns:xlink", "width", "height", "role", "focusable", "viewBox", "class", "stroke", "fill", "stroke-width", "d", "transform", "id", "xlink:href", "href", "x", "y", "x1", "y1", "x2", "y2", "rx", "ry", "r", "points", "clip-path", "font-size", "font-family", "dx", "dy", "text-anchor", "aria-labelledby", "aria-hidden", "preserveAspectRatio"]);
let renderSequence = 0;
function safeTree(root: LiteNode, prefix: string): SafeSvgNode | string | null {
  let nodes = 0;
  const walk = (node: LiteNode): SafeSvgNode | string | null => {
    if (++nodes > 30000) throw new RangeError("Rendered math exceeded the node bound.");
    const kind = adaptor.kind(node);
    if (kind === "#text") return adaptor.value(node);
    if (!tags.has(kind)) return null;
    const element = node as LiteElement, props: Record<string, string> = {};
    for (const {name, value} of adaptor.allAttributes(element)) {
      if ((!attributes.has(name) && !/^data-[a-z0-9-]+$/.test(name)) || value.length > 100000) continue;
      if ((name === "href" || name === "xlink:href") && !/^#[^\s]+$/.test(value)) continue;
      if ((name === "fill" || name === "stroke") && !/^(?:none|currentColor|#[0-9a-fA-F]{3,8}|[A-Za-z]{1,30})$/.test(value)) continue;
      if (name === "clip-path" && !/^url\(#[A-Za-z0-9_:.-]+\)$/.test(value)) continue;
      props[name] = name === "id" ? prefix + value : (name === "href" || name === "xlink:href") ? `#${prefix}${value.slice(1)}`
        : name === "clip-path" ? value.replace("url(#", `url(#${prefix}`)
        : name === "aria-labelledby" ? value.split(/\s+/).map(id => prefix + id).join(" ") : value;
    }
    return {tag: kind, attributes: props, children: adaptor.childNodes(element).map(walk).filter((value): value is SafeSvgNode | string => value !== null)};
  };
  return walk(root);
}

export function renderMathDocument(equations: Equation[], macros: SafeMathMacros = {}): Map<string, RenderedEquation> {
  const output = new Map<string, RenderedEquation>();
  const prefix = `wbm${++renderSequence}-`;
  let configured: SafeMathMacros;
  try {configured = validateMathMacros(macros);} catch (error) {
    for (const equation of equations) output.set(equation.id, {id: equation.id, tree: null, diagnostics: [String((error as Error).message)]});
    return output;
  }
  const errors = new Map<string, string[]>();
  const tex = new TeX({packages: DEFAULT_MATH_CONFIG.packages, tags: "ams", macros: configured,
    maxMacros: DEFAULT_MATH_CONFIG.limits.maxMacros, maxBuffer: DEFAULT_MATH_CONFIG.limits.maxBuffer,
    formatError: (jax: TeX<unknown, unknown, unknown>, error: Error) => {
      const key = (jax as unknown as {latex: string}).latex;
      errors.set(key, [...(errors.get(key) ?? []), error.message.slice(0, 240)]);
      return jax.formatError(error as never);
    }});
  const svg = new SVG({fontCache: "local"});
  const document = mathjax.document("", {InputJax: tex, OutputJax: svg});
  const candidates: Array<{equation: Equation; item: any}> = [];
  const labels = new Set(equations.map(value => value.label).filter(Boolean));
  for (const [index, equation] of equations.entries()) {
    const diagnostics = [...equation.diagnostics];
    if (index >= DEFAULT_MATH_CONFIG.limits.maxDocumentEquations || equation.latex.length > DEFAULT_MATH_CONFIG.limits.maxEquationCharacters) diagnostics.push("Math input exceeds the configured finite bound; original TeX is preserved.");
    if (hasUnsafeCommand(equation.latex)) diagnostics.push("This TeX command is disabled; original TeX is preserved.");
    for (const match of equation.latex.matchAll(/\\(?:eqref|ref)\s*\{([^{}]+)\}/g)) if (!labels.has(match[1])) diagnostics.push(`Unresolved equation reference: ${match[1]}`);
    for (const name of texCommands(equation.latex)) {
      // Macro tables store bare names. Delimiters such as \\langle are
      // registered with their leading backslash in the bundled MathJax.
      if (!tex.parseOptions.handlers.get("macro").contains(name) &&
          !tex.parseOptions.handlers.get("delimiter").contains("\\" + name)) {
        diagnostics.push(`Unsupported macro: \\${name}`);
      }
    }
    output.set(equation.id, {id: equation.id, tree: null, diagnostics: [...new Set(diagnostics)]});
    if (diagnostics.some(value => value.startsWith("Math input") || value.startsWith("This TeX"))) continue;
    const item = new document.options.MathItem(equation.latex, tex, equation.display);
    item.start.node = adaptor.body(document.document as never);
    item.setMetrics(16, 8, 800, 1000000, 1);
    document.math.push(item);
    candidates.push({equation, item});
  }
  try {
    // MathJax's document compile phase resolves forward references itself.
    document.compile(); document.typeset();
    for (const {equation, item} of candidates) {
      const rendered = output.get(equation.id)!;
      const children = adaptor.childNodes(item.typesetRoot as LiteElement);
      const svgNode = children.find(node => adaptor.kind(node) === "svg");
      const tree = svgNode ? safeTree(svgNode, prefix) : null;
      rendered.tree = typeof tree === "string" ? null : tree;
      rendered.diagnostics = [...new Set([...rendered.diagnostics, ...(errors.get(equation.latex) ?? [])])];
    }
  } catch (error) {
    for (const {equation} of candidates) output.get(equation.id)!.diagnostics.push(`Math rendering unavailable: ${String((error as Error).message).slice(0, 180)}`);
  }
  return output;
}
