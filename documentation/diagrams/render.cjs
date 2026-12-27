#!/usr/bin/env node
'use strict';
// Render a checked collection with a trusted local toolchain. Readers need no JavaScript.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {createHash} = require('node:crypto');
const {parseArgs} = require('node:util');

function ensure(ok, text) {
  if (!ok) throw new Error(text);
}

function local(raw, directory = false) {
  ensure(raw && !raw.split(path.sep).some(p => ['..', 'external_references'].includes(p)),
    'Supply a non-excluded physical path without parent traversal');
  const file = path.resolve(raw);
  let current = path.parse(file).root;
  for (const part of file.split(path.sep).filter(Boolean)) {
    current = path.join(current, part);
    ensure(!fs.lstatSync(current).isSymbolicLink(), 'Select a physical path');
  }
  const stat = fs.statSync(file);
  ensure(directory ? stat.isDirectory() : stat.isFile(), 'Unexpected tool or collection type');
  return file;
}

const style = `
:root{color-scheme:light;--paper:#faf9f5;--ink:#182e36;--muted:#4e6267;--line:#d6dcd7;--accent:#28656a;--amber:#82542e}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);background:var(--paper);font:17px/1.53 system-ui,sans-serif}
a{color:var(--accent);text-decoration-thickness:1px;text-underline-offset:.18em}
a:hover,a:focus-visible{color:var(--amber);text-decoration:underline}
a:focus-visible{outline:2px solid currentColor;outline-offset:3px}
main{max-width:1450px;margin:auto;display:grid;grid-template-columns:280px minmax(0,1fr);column-gap:clamp(24px,3.8vw,60px);padding:0 3vw}
nav{grid-column:1;grid-row:1 / span 2;height:100vh;overflow:auto;position:sticky;top:0;padding:24px 18px 24px 0;border-right:1px solid var(--line);font-size:14px;line-height:1.42;scrollbar-width:thin}
nav h2,header>p:first-of-type,.eyebrow{font-size:13px;font-weight:650;letter-spacing:.06em;text-transform:uppercase;color:var(--accent);margin:0 0 12px}
nav strong{font-size:14px}
nav p{margin:22px 0 5px}
nav a{text-decoration:none;display:block;padding:4px 6px}
nav li{margin:.16rem 0}
nav ul{margin:.15rem 0 1.1rem;padding:0;list-style:none}
nav a:hover,nav a:focus-visible{background:#e8f1ed}
header{grid-column:2;min-width:0;margin:23px 0 15px}main>div{grid-column:2}
h1,h2{font-family:Georgia,"Liberation Serif",serif;font-weight:500;line-height:1.13;text-wrap:pretty;margin:0}
h1{font-size:clamp(34px,3vw,46px);letter-spacing:-.03em}
h2{font-size:clamp(27px,2.1vw,36px);letter-spacing:-.015em}
header p,.intro,.links{font-size:15px;max-width:86ch;margin:.65em 0}
header>p:first-of-type{max-width:none;display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin-top:12px}header .credit{color:var(--muted);font-size:13px}
article{border-top:1px solid var(--line);padding:27px 0 32px;scroll-margin-top:6px;min-width:0}
article:target{border-top:2px solid var(--accent)}
article p{max-width:86ch}
article .eyebrow{letter-spacing:.025em;margin-bottom:9px}
article .limit{border-left:3px solid var(--amber);padding-left:17px;font-size:16px;max-width:85ch}
article .links{font-size:14px;margin-top:18px}
details{margin:1rem 0}
summary{font-size:16px;font-weight:600;color:var(--accent);cursor:pointer;padding:9px 0}
summary:focus-visible,figure:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
figure{margin:4px 0;padding:18px 8px;border:1px solid var(--line);background:#fff;overflow:auto;max-width:100%}
svg{display:block;max-width:none;margin:auto;height:auto;font-family:"Liberation Sans",Arial,sans-serif;font-size:16px}
svg text{text-anchor:middle;fill:var(--ink)}
svg .node rect.label-container{stroke:#669493;stroke-width:1.35px;fill:#edf5f2;rx:7px;ry:7px}
svg .node polygon{stroke:#3b7476;stroke-width:1.7px;fill:#f8faf8}
svg .node.stop rect.label-container{fill:#fff6e9;stroke:#ad7a4c;stroke-dasharray:4 2}
svg .node.first rect.label-container{fill:#28656a;stroke:#28656a}
svg .node.first text{fill:white}
svg .node .label rect,svg .edgeLabel rect{fill:none;stroke:none}
svg .edgeLabel .background{fill:white;opacity:.96}
svg .edgeLabel text{text-anchor:start;fill:#183d41;stroke:white;stroke-width:6px;stroke-linejoin:round;paint-order:stroke}
svg .flowchart-link{fill:none;stroke:#526c73;stroke-width:1.55px}
svg marker path{stroke:#526c73;fill:#526c73}
footer{padding:10px 0 50px;border-top:2px solid var(--accent);font-size:15px}
footer h2{margin-top:24px;font-size:24px}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:.6em;vertical-align:top;border-bottom:1px solid var(--line)}
th{background:#e5efeb}
td:first-child{width:25%}
article h3{margin:1.75em 0 .4em;font-size:21px}
code{font: .89em/1.5 ui-monospace,monospace;overflow-wrap:anywhere}
article li,footer li{margin:.65em 0;max-width:84ch}
article table{font-size:15px;line-height:1.54;margin:1.5em 0;background:white;overflow-wrap:anywhere}
@media(max-width:980px){main{display:block}nav{height:auto;position:static;border:0}nav ul{padding-left:0}nav a{padding-left:0}header .credit{display:inline-block}}
@media print{body{font-size:11pt;background:white}main{display:block}nav{display:none}article{padding:1em 0;break-inside:avoid}main.security article{break-inside:auto}tr{break-inside:avoid}.security .links:has(>a[href="#find-a-decision"]:only-child){display:none}h2,h3,.eyebrow{break-after:avoid}details::details-content{content-visibility:visible}summary{display:none}figure{padding:0;border:0;break-inside:avoid}svg{max-width:100%;max-height:62vh}footer{break-before:auto}}
`;

async function render() {
  const {values: v, positionals} = parseArgs({options: {
    ontology: {type:'string'}, mermaid: {type:'string'}, chromium: {type:'string'},
    pandoc: {type:'string'}, output: {type:'string'}, security: {type:'boolean'}, help: {type:'boolean'}
  }, allowPositionals:true});
  if (v.help) {
    console.log('node render.cjs COLLECTION [--security] --ontology DIRECTORY [--mermaid FILE] --chromium FILE --pandoc FILE --output NEW.html');
    return;
  }
  ensure(positionals.length === 1 && v.output && /^[\w.-]+\.html$/.test(path.basename(v.output)),
    'Choose one collection and one new HTML filename. See --help');
  const root = local(positionals[0], true);
  const ontology = local(v.ontology, true);
  const output = path.join(local(path.dirname(v.output), true), path.basename(v.output));
  const pandoc = local(v.pandoc), executablePath = local(v.chromium);
  for (const boundary of [root, ontology, path.dirname(__dirname)]) {
    ensure(!output.startsWith(boundary + path.sep), 'Keep the candidate outside the inputs');
  }
  ensure(!fs.existsSync(output), 'Choose a new output file');
  const options = {encoding:'utf8', maxBuffer:8 * 1024 * 1024, timeout:30000};
  const source = execFileSync('python3', ['-IB', path.join(__dirname, 'build.py'),
    root, '--ontology', ontology, '--reader',v.security ? 'security' : 'workflows'], options);
  const digest = createHash('sha256').update(source).digest('hex');
  // Only the projection above can supply text. Preserve diagram bytes across Pandoc conversion.
  ensure(!source.includes('WBFIGURE'), 'Reserved figure marker in the source');
  const charts = [];
  // The checked builder verifies each registered entry in its original section.
  // A drawing belongs to one page only. Reject any additional raw fence.
  const text = source.replace(/<!-- wb:diagram ([a-z0-9-]+) -->\n```mermaid\n([^`]+)```\n<!-- \/wb:diagram -->/g,
    (_, key, graph) => {
      charts.push({key, graph});
      return 'WBFIGURE' + charts.length;
    });
  ensure(new Set(charts.map(c=>c.key)).size === charts.length &&
    !text.includes('```') && !text.includes('<!-- wb:diagram') && !text.includes('<!-- /wb:diagram'),
    'Expected checked drawings with distinct identifiers');
  const engine = charts.length ? local(v.mermaid) : null;
  const html = execFileSync(pandoc, ['--sandbox','-f','gfm-raw_html','-t','html5','--wrap=none'],
    {...options, input:text});
  const {chromium} = require('playwright-core');
  const browser = await chromium.launch({executablePath, headless:true, args:['--disable-background-networking']});
  let result;
  try {
    const page = await browser.newPage({viewport:{width:1440,height:900}, serviceWorkers:'block'});
    await page.route('**/*', route => route.abort());
    if (engine) await page.addScriptTag({path:engine});
    result = await page.evaluate(async ({html, charts, security}) => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const nodes = [...doc.body.children];
      for (const el of doc.querySelectorAll('body *')) {
        if (!/^(H[1-4]|P|A|STRONG|EM|CODE|PRE|UL|OL|LI|TABLE|THEAD|TBODY|TH|TR|TD|BR|HR)$/.test(el.tagName) ||
            [...el.attributes].some(a=>!['class','id','href','start'].includes(a.name) && !(el.tagName==='OL' && a.name==='type' && a.value==='1')))
          throw new Error('Review active or unexpected markup '+el.tagName+' '+el.getAttributeNames().join(','));
        if (el.hasAttribute('href') && el.getAttribute('href').split('/').includes('..'))
          throw new Error('Keep relative references inside the guide root');
        if (el.hasAttribute('href') && !/^(?:#[a-z0-9-]+|[a-zA-Z0-9][a-zA-Z0-9._/#-]*|https:\/\/(?:docs\.docker\.com|developers\.openai\.com|github\.com)\/[a-zA-Z0-9/#._-]+)$/.test(el.getAttribute('href')))
          throw new Error('Unexpected reference in the guide');
      }
      function get(tag, parent, cls = '') {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        parent.append(el);
        return el;
      }
      const main = document.createElement('main');
      if (security) main.className = 'security';
      const header = get('header',main);
      const nav = get('nav',main);
      nav.setAttribute('aria-label','Questions');
      const content = get('div',main);
      content.style.minWidth = '0';
      const start = nodes.findIndex(n => n.id === 'find-a-decision');
      const first = nodes.findIndex((n,i) => i>start && n.tagName==='H2');
      const endId = security ? 'before-using-a-site' : 'edit-this-guide';
      const last = nodes.findIndex(n => n.id === endId);
      if (start<5 || first<start || last<first) throw new Error('Review guide navigation');
      const title = nodes[0].textContent;
      if (!/^[A-Za-z0-9][A-Za-z0-9 -]*\??$/.test(title)) throw new Error('Review guide title');
      const credit = nodes[1].firstElementChild;
      credit.className = 'credit';
      const tools = nodes[4];
      const self = tools.querySelector(security ? 'a[href="SECURITY.html"]' : 'a[href="WORKFLOWS.html"]');
      self.textContent = 'Markdown guide';
      self.setAttribute('href',security ? 'SECURITY.md' : 'WORKFLOWS.md');
      if (!security) tools.querySelector('a[href="SCRIPTS.md"]').setAttribute('href','SCRIPTS.html');
      nodes[2].prepend(credit);
      header.append(nodes[0],nodes[2],nodes[3],tools,...nodes.slice(5,start));
      if (security) header.append(nodes[first-1]);
      nav.append(...nodes.slice(start,first-1));
      get('a',nav).textContent = 'Sources and notices';
      nav.lastElementChild.setAttribute('href','#'+endId);
      if (security) nav.lastElementChild.textContent = 'Site checks and evidence';
      if (charts.length) mermaid.initialize({startOnLoad:false, securityLevel:'strict', htmlLabels:false,
        deterministicIds:true, deterministicIDSeed:'wb', theme:'base',
        themeVariables:{fontSize:'16px',fontFamily:'"Liberation Sans",Arial,sans-serif'},
        flowchart:{useMaxWidth:false,curve:'basis',htmlLabels:false,rankSpacing:36,nodeSpacing:24,padding:12}});
      const heading = nodes.slice(first,last).filter(n=>n.tagName==='H2');
      if (!heading.length) throw new Error('Review decision headings');
      async function draw(article, h, explain, limit, {key,graph}) {
        if (graph.split('\n')[1] !== '    accTitle: '+h.textContent) throw new Error('Review '+key);
        const panel = get('details',article);
        get('summary',panel).textContent = 'Show the decision diagram';
        const figure = get('figure',panel);
        figure.tabIndex = 0;
        figure.setAttribute('aria-label',h.textContent+' Scroll within the diagram if needed.');
        figure.dataset.diagram = key;
        const id = 'wb_'+key.replaceAll('-','_');
        const {svg} = await mermaid.render(id,graph);
        figure.innerHTML = svg;
        const graphic = figure.querySelector('svg');
        graphic.querySelectorAll('style').forEach(e=>e.remove());
        if (graphic.querySelector('a, foreignObject, script, image, use, iframe, [href], animate, set') ||
            [...graphic.querySelectorAll('*')].some(el=>el.getAttributeNames().some(a=>/^on/i.test(a))))
          throw new Error('Expected static drawing '+key);
        // Mermaid repeats node and edge IDs between figures. Retain the unique marker and title IDs.
        graphic.querySelectorAll('[id]').forEach(n=>{
          if (!['marker','title','desc'].includes(n.localName)) n.id = id+'__'+n.id;
        });
        const drawn = [...graphic.querySelectorAll('.node')];
        const expected = [...graph.matchAll(/^    (n_\w+)[\[{]"([^"]+)"/gm)];
        const edges = [...graph.matchAll(/^    (n_\w+) -->(?:\|([^|]+)\|)? (n_\w+)$/gm)];
        if (drawn.length !== expected.length || graphic.querySelectorAll('.flowchart-link').length !== edges.length)
          throw new Error('Incomplete figure '+key);
        const stop = new Set(edges.filter(e=>e[2]==='No').map(e=>e[3]));
        const norm = s=>s.replace(/\s+/g,'');
        for (const [j,[,name,label]] of expected.entries()) {
          const n = drawn.find(el=>el.id.includes('flowchart-'+name+'-'));
          if (!n || norm(n.textContent)!==norm(label)) throw new Error('Check label in '+key+' / '+name);
          if (!j) n.classList.add('first');
          if (stop.has(name)) n.classList.add('stop');
        }
        const labels = [...graphic.querySelectorAll('.edgeLabel')].map(e=>norm(e.textContent)).filter(Boolean);
        if (labels.sort().join('|') !== edges.map(e=>norm(e[2]||'')).filter(Boolean).sort().join('|'))
          throw new Error('Check route labels in '+key);
        graphic.setAttribute('role','img');
        graphic.setAttribute('aria-describedby', id+'_explain '+id+'_limit');
        explain.id = id+'_explain';
        limit.id = id+'_limit';
      }
      // Preserve whole sections, including tables and examples on pages without a diagram.
      let used = 0;
      for (const [i,h] of heading.entries()) {
        const pos = nodes.indexOf(h);
        const next = i+1 < heading.length ? nodes.indexOf(heading[i+1]) : last;
        const [,component,explain,...body] = nodes.slice(pos,next);
        const marker = body[0]?.textContent.startsWith('WBFIGURE') ? body.shift() : null;
        const [limit,links,...extra] = body;
        if ([component,explain,limit,links].some(n=>n?.tagName !== 'P') ||
            !links.querySelector('a[href="#find-a-decision"]')) throw new Error('Review '+h.id);
        const article = get('article',content);
        article.id = h.id;
        h.removeAttribute('id');
        component.className = 'eyebrow';
        component.prepend(String(i+1).padStart(2,'0')+' / '+heading.length+'   ·   ');
        limit.className = 'limit';
        links.className = 'links';
        for (const link of links.querySelectorAll('a[href^="wb-security-intake/SECURITY.md#"]')) {
          link.setAttribute('href',link.getAttribute('href').replace('SECURITY.md#','SECURITY.html#'));
        }
        article.append(component,h,explain,limit);
        if (marker) {
          if (marker.textContent !== 'WBFIGURE'+(used+1) || !charts[used])
            throw new Error('Unexpected diagram order');
          await draw(article,h,explain,limit,charts[used++]);
        }
        article.append(...extra,links);
      }
      if (used !== charts.length || main.textContent.includes('WBFIGURE'))
        throw new Error('Unplaced drawing');
      const footer = get('footer',content);
      if (!security) footer.append(nodes[first-1]);
      footer.append(...nodes.slice(last));
      if (main.querySelector('script, [src], iframe, object, embed, link') ||
          [...main.querySelectorAll('a[href^="#"]')].some(a=>!main.querySelector(a.getAttribute('href'))))
        throw new Error('Check links and static content');
      return {title,body:main.outerHTML};
    }, {html, charts, security:v.security});
  } finally { await browser.close(); }
  const full = `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="author" content="Gunwoo Park"><meta name="source-sha256" content="${digest}">
<title>${result.title} | wb</title><style>${style}</style></head>
<body>${result.body}</body></html>
`;
  fs.writeFileSync(output, full, {flag:'wx',mode:0o600});
  console.log(JSON.stringify({diagrams:charts.length, source_sha256:digest, bytes:Buffer.byteLength(full)}));
}
render().catch(err=>{ console.error('Review required. '+err.message); process.exitCode = 1; });
