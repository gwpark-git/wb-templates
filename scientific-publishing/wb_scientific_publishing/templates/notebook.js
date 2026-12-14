/* Copyright (c) 2026 Gunwoo Park. MIT. No network, external code or kernel. */
(() => {
  "use strict";
  const start = (node,index) => {
  const suffix = node.id.slice("panel-measurements".length);
  const host = document.getElementById("measurement-view"+suffix);
  if (!host) return;
  const board = host.querySelector(".board");
  const data = JSON.parse(node.textContent);
  const colors = ["#006963", "#ac4423", "#4453a3", "#89601b", "#5c8143", "#aa467b"];
  const tickLabel = x => Math.abs(x)>=1000 || (x!==0 && Math.abs(x)<.01) ? x.toExponential(1).replace("e+","e") : String(+x.toPrecision(3));
  const fmt = n => !Number.isFinite(n) ? "—" : n === 0 ? "0" :
    Math.abs(n) >= 1e4 || Math.abs(n) < .001 ? n.toExponential(3) : String(+n.toPrecision(5));
  const el = (parent, tag, cls, label) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (label !== undefined) node.textContent = label;
    if (parent) parent.append(node);
    return node;
  };
  const button = (parent, text, run) => {
    const b = el(parent, "button", "", text);
    b.type = "button";
    b.addEventListener("click", run);
    return b;
  };
  const labelled = (parent, title, tag, id, type) => {
    const box = el(parent, "label", "option " + id);
    el(box, "span", "", title);
    const input = el(box, tag);
    input.id = "nb-" + id + suffix;
    if (type) input.type = type;
    return input;
  };
  const choices = (input, entries, value) => {
    input.replaceChildren(...entries.map((name, i) => new Option(name, String(i))));
    input.value = String(value);
  };
  function svg(parent, name, attrs = {}, text) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [k,v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }
  const pos = n => n.toFixed(2);
  // One scale per quantity. The comparison never mixes unlike axes.
  function graph(parent, row, axis, series, at, showSE, full, window) {
    const fig = el(parent, "figure", "curve");
    el(fig, "strong", "", axis.title);
    el(fig, "small", "", axis.unit);
    const x = row.x, lo = x[0], hi = full ? x.at(-1) : (axis.limit ?? x.at(-1));
    const indices = x.map((_,i)=>i).filter(i=>x[i]<=hi);
    const narrow = row.axes.length > 1;
    const w = narrow ? 375 : 620, h = narrow ? 224 : 248;
    const left = 84, right = w-28, top = 14, bottom = h-33;
    const g = svg(fig,"svg",{viewBox:"0 0 "+w+" "+h,role:"img","aria-label":axis.title+" in "+axis.unit});
    let min=Infinity, max=-Infinity;
    for (const line of series) for (const i of indices) {
      const error = showSE && line.se ? line.se[i] : 0;
      min = Math.min(min, line.y[i]-error);
      max = Math.max(max, line.y[i]+error);
    }
    if (max===min) {const scale=Math.abs(max)*.1||1;min-=scale;max+=scale;}
    const pad = (max-min)*.09;
    const sx = t => left+(right-left)*(t-lo)/(hi-lo);
    const sy = y => top+(bottom-top)*(max+pad-y)/(max-min+2*pad);
    if (window) {
      svg(g, "rect", {x:sx(window[0]),y:top,width:sx(window[1])-sx(window[0]),height:bottom-top,
        fill:"#ede1bf",opacity:".5",class:"window"});
    }
    for (let j=0;j<=4;j++) {
      const val=min+(max-min)*j/4;
      svg(g,"path",{d:"M"+left+" "+sy(val)+"H"+right,stroke:"#dce4e1"});
      svg(g,"text",{x:left-7,y:sy(val)+4,"text-anchor":"end"},tickLabel(val));
      const tick=lo+(hi-lo)*j/4;
      svg(g,"text",{x:sx(tick),y:bottom+21,"text-anchor":j===4?"end":"middle"},tickLabel(tick));
    }
    if (min<0 && max>0) svg(g,"path",{d:"M"+left+" "+sy(0)+"H"+right,stroke:"#a8b7b2"});
    for (const t of axis.marks||[]) if (lo<=t && t<=hi)
      svg(g,"path",{d:"M"+sx(t)+" "+top+"V"+bottom,stroke:"#798d8c","stroke-dasharray":"5,4"});
    if (x[at]<=hi) svg(g,"path",{class:"marker",d:"M"+sx(x[at])+" "+top+"V"+bottom,stroke:"#98671e"});
    const legend = el(fig, "figcaption");
    el(legend, "span", "xlabel",row.xlabel+" · "+fmt(x[at]));
    series.forEach((line,j)=>{
      const color=colors[j%colors.length];
      const pts=(sign=0)=>indices.map(i=>pos(sx(x[i]))+","+pos(sy(line.y[i]+(sign ? sign*line.se[i] : 0))));
      if (showSE && line.se) svg(g,"polygon",{class:"band",points:pts(1).concat(pts(-1).reverse()).join(" "),fill:color,opacity:.14});
      if (line.dots) {
        for (const i of indices.filter(i=>i%3===0)) svg(g,"circle",{cx:sx(x[i]),cy:sy(line.y[i]),
          r:3.3,fill:"none",stroke:color,"stroke-width":1.4,class:"sample"});
      } else {
        svg(g,"polyline",{points:pts().join(" "),stroke:color,"stroke-width":2.2,fill:"none",class:"series"});
      }
      if (x[at]<=hi) svg(g,"circle",{cx:sx(x[at]),cy:sy(line.y[at]),r:4.2,stroke:"white",
          fill:color,class:"chosen","data-y":line.y[at]});
      const metric=el(legend, "span", "reading",line.name+"  "+fmt(line.y[at])+(line.se&&showSE?" ± "+fmt(line.se[at]):""));
      metric.style.color=color;
      metric.dataset.value=String(line.y[at]);
    });
    if (x[at]>hi) el(legend,"em","","Cursor outside the displayed interval.");
  }

  // Decode one movie on first selection. Contacts can occur between samples.
  const movies = new WeakMap();
  function track(parent, row, frame, view, arrows, trail) {
    const m=row.motion, L=m.box, n=m.particles, contact=m.contacts[frame];
    if (!movies.has(m)) {
      const raw=Uint8Array.from(atob(m.positions),ch=>ch.charCodeAt(0));
      const view=new DataView(raw.buffer);
      const points=new Float32Array(raw.length/4);
      const bounds=[Infinity,Infinity,-Infinity,-Infinity];
      for (let i=0;i<points.length;i++){
        const d=i%3, val=view.getFloat32(i*4,true);
        points[i]=val;
        if (d<2) { bounds[d]=Math.min(bounds[d],val); bounds[d+2]=Math.max(bounds[d+2],val); }
      }
      movies.set(m,{points,bounds});
    }
    const {points,bounds}=movies.get(m);
    const t=frame*n*3, center=[points[t],points[t+1],points[t+2]];
    const half=view===2 ? .52*Math.max(bounds[2]-bounds[0],bounds[3]-bounds[1]) || L/2 : L/2;
    const middle=dim=>view===2 ? (bounds[dim]+bounds[dim+2])/2 : view===1 ? L/2 : 0;
    const mid=[middle(0),middle(1)];
    const nearest=z=>{const a=Math.floor(z);return z-a===.5 && a%2===0 ? a : Math.round(z);};
    const transform=(v,d)=>{
      if (view===2) return v;
      if (view===1) return ((v%L)+L)%L;
      const r=v-center[d]; return r-L*nearest(r/L);
    };
    const position=(array,i)=>[0,1,2].map(d=>transform(array[i+d],d));
    const sx=x=>200+170*(x-mid[0])/half, sy=y=>195-170*(y-mid[1])/half;
    const fig=el(parent,"figure","movie");
    el(fig,"strong","","Tracer and solvent");
    el(fig,"small","","xy projection · nm");
    const g=svg(fig,"svg",{viewBox:"0 0 400 400",role:"img","aria-label":"Saved particle positions in nm"});
    const clip=svg(svg(g,"defs"),"clipPath",{id:"motion-bounds"+suffix});
    svg(clip,"rect",{x:30,y:25,width:340,height:340});
    svg(g,"rect",{x:30,y:25,width:340,height:340,fill:"#f1f5ef",stroke:"#b5c6bf"});
    const pts=svg(g,"g",{"clip-path":"url(#motion-bounds"+suffix+")"});
    if (view===0) svg(pts,"circle",{cx:sx(0),cy:sy(0),r:m.radius*170/half,stroke:"#869a99",fill:"none","stroke-dasharray":"5 4"});
    if (trail) {
      let path="", prev=null;
      for(let f=Math.max(0,frame-40); f<=frame;f++){
        const p=position(points,f*n*3);
        const jump=prev && view!==2 && p.some((q,d)=>Math.abs(q-prev[d])>L/2);
        path+=(!prev || jump ? "M":"L")+pos(sx(p[0]))+" "+pos(sy(p[1]));
        prev=p;
      }
      svg(pts,"path",{d:path,stroke:colors[1],"stroke-width":2.1,fill:"none",class:"trail"});
    }
    let dots="";
    for(let i=1;i<n;i++) {
      const p=position(points,t+i*3);
      dots+="M"+pos(sx(p[0]))+" "+pos(sy(p[1]))+"h.01";
    }
    svg(pts,"path",{d:dots,stroke:colors[0],"stroke-linecap":"round","stroke-width":4,opacity:.56,fill:"none",class:"solvent"});
    const p=position(points,t);
    svg(pts,"circle",{cx:sx(p[0]),cy:sy(p[1]),r:6,fill:colors[1],stroke:"#fff","stroke-width":1.4,
                      "data-x":p[0],"data-y":p[1],class:"tracer"});
    if (contact.index>0) {
      const pair=[position(contact.pair,0),position(contact.pair,3)];
      svg(pts,"circle",{cx:sx(pair[1][0]),cy:sy(pair[1][1]),r:5,fill:"#db982f",stroke:"#172e37"});
      if (arrows && Math.hypot(...contact.direction)>0) pair.forEach(([x,y],j)=>{
        const dx=(j?-1:1)*44.2*contact.direction[0],dy=(j?1:-1)*44.2*contact.direction[1];
        const angle=Math.atan2(dy,dx)*180/Math.PI, len=Math.hypot(dx,dy);
        svg(pts,"path",{d:"M0 0H"+len+"m-6 -4l6 4 -6 4",stroke:j?colors[2]:colors[1],
          fill:"none","stroke-width":2,transform:"translate("+sx(x)+" "+sy(y)+") rotate("+angle+")",class:"arrow"});
      });
    }
    for(const dir of [-1,0,1]) {
      svg(g,"text",{x:200+dir*170,y:384,"text-anchor":dir<0?"start":dir>0?"end":"middle"},tickLabel(mid[0]+dir*half));
      svg(g,"text",{x:18,y:199-dir*170,"text-anchor":dir>0?"end":dir<0?"start":"middle",transform:"rotate(-90 18 "+(195-dir*170)+")"},tickLabel(mid[1]+dir*half));
    }
    const caption=el(fig,"figcaption");
    el(caption,"span","reading","Tracer ("+fmt(p[0])+", "+fmt(p[1])+") nm");
    el(caption,"span","contact",contact.message);
  }


  // A changed window is a browser calculation on stored means. No new uncertainty is inferred.
  function windowEstimate(row, a, b) {
    const calc=row.calculator, t=row.x, lines=row.axes[0].lines;
    if (calc.kind==="paired") {
      const shift=line=>line.y[b]-line.y[a];
      return (shift(lines[0])-shift(lines[1]))/((t[b]-t[a])*calc.divisor);
    }
    const avg=t.slice(a,b+1).reduce((s,x)=>s+x,0)/(b-a+1);
    let xy=0,xx=0;
    for (let j=a;j<=b;j++){xy+=(t[j]-avg)*lines[0].y[j];xx+=(t[j]-avg)**2;}
    return xy/(xx*calc.divisor);
  }

  const tabs=el(board,"div","panel-tabs");
  tabs.setAttribute("role","group");
  tabs.setAttribute("aria-label","Saved measurements");
  const controls=el(board,"div","options"), chosen=labelled(controls,"Saved case","select","case");
  const compare=labelled(controls,"Compare","select","comparison");
  const view=labelled(controls,"Position frame","select","frame-type");
  choices(view,["Tracer-centered","Wrapped","Unwrapped"],0);
  const label=el(board,"div","selected-label");
  const flags=el(board,"div","flags");
  const arrows=labelled(flags,"Pair arrows","input","arrows","checkbox");
  const trail=labelled(flags,"Tracer trail","input","trail","checkbox");
  const band=labelled(flags,"Show SE","input","error","checkbox");
  const wide=labelled(flags,"Full lag range","input","full","checkbox");
  button(flags,"Reset view",()=>selectPanel(active));
  const plots=el(board,"div","plots");
  const cursor=el(board,"div","cursor");
  const play=button(cursor,"Play",()=>{if (timer) { stop();return; }
    if (+frame.value===+frame.max) frame.value=0;
    play.textContent="Pause";timer=setInterval(()=>{
      frame.value=String(+frame.value+1); change();
      if (+frame.value>=+frame.max) stop();
    },310);
  });
  const frame=labelled(cursor,"Sample","input","sample","range");
  const instant=el(cursor,"output","instant");
  board.insertBefore(cursor,plots);
  const summary=el(board,"div","outcomes");
  const editor=el(board,"div","window-tools");
  el(editor,"strong","","Try a different measurement window");
  const inputs=el(editor,"div","window-range");
  const from=labelled(inputs,"Start","input","start","range");
  const to=labelled(inputs,"End","input","end","range");
  const estimate=el(editor,"output","estimate");
  const caveat=el(editor,"small");
  const note=el(board,"p","limitations");
  el(board,"p","viewer-state","Offline view · saved arrays only");
  button(editor,"Original window",()=>{loadWindow();change()});
  let active=0, timer=null;
  const panel=()=>data.panels[active], current=()=>panel().cases[+chosen.value];
  const buttons=data.panels.map((p,i)=>button(tabs,p.name,()=>selectPanel(i)));
  function stop(){clearInterval(timer);timer=null;play.textContent="Play";}
  function loadWindow() {
    const row=current(), c=row.calculator;
    editor.hidden=!c;
    if(!c) return;
    from.min=0; from.max=row.x.length-2;from.value=c.start;
    to.min=1;to.max=row.x.length-1;to.value=c.end;
  }
  function selectPanel(i){
    active=i;
    const p=panel();
    buttons.forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)));
    choices(chosen,p.cases.map(c=>c.label),p.initial);
    choices(compare,["One series",...(p.compare||[])],p.compare?.length?1:0);
    compare.parentElement.hidden=!p.compare?.length;
    view.value="0";
    band.checked=arrows.checked=trail.checked=true;
    wide.checked=false;
    note.textContent=p.note;
    selectCase();
  }
  function selectCase(){
    stop();
    const row=current();
    label.textContent=row.label;
    frame.min=0;frame.max=row.x.length-1;frame.step=1;
    frame.value=row.motion?1:Math.round((row.x.length-1)/5);
    for(const input of [arrows,trail,view]) input.parentElement.hidden=!row.motion;
    play.hidden=!row.motion;
    band.parentElement.hidden=!row.axes.some(a=>a.lines.some(l=>l.se));
    wide.parentElement.hidden=!row.axes.some(a=>a.limit);
    frame.parentElement.firstChild.textContent=row.motion?"Frame":"Sample";
    loadWindow();
    change();
  }
  function change() {
    const p=panel(), row=current(), k=+frame.value;
    const compareKey=p.compare?.[+compare.value-1];
    const rows=!compareKey ? [row] : p.cases.filter(c=>
      Object.keys(row.groups).every(key=>key===compareKey || c.groups[key]===row.groups[key]));
    plots.replaceChildren();
    plots.className="plots"+(row.motion?" with-motion":"");
    instant.textContent=fmt(row.x[k])+" "+(row.xlabel.match(/\(([^()]*)\)$/)?.[1]||"")+" · "+k+"/"+frame.max;
    if(row.motion) track(plots,row,k,+view.value,arrows.checked,trail.checked);
    const start=+from.value,end=+to.value;
    const output=el(plots,"div","series-list");
    row.axes.forEach((axis,i)=>{
      const lines=compareKey?rows.map(c=>({...c.axes[i].lines[0],name:c.groups[compareKey]})):axis.lines;
      graph(output,row,axis,lines,k,band.checked,wide.checked,
            row.calculator && i===0 ? [row.x[start], row.x[end]] : null);
    });
    summary.replaceChildren();
    rows.forEach((r,j)=>{
      const line=el(summary,"p","result");
      if(compareKey) el(line,"strong","",r.groups[compareKey]+"   ").style.color=colors[j%colors.length];
      el(line,"span","",r.caption);
    });
    summary.dataset.series=String(rows.length);
    if(compareKey && rows.length===1) el(summary,"p","single","Only one matching condition is available.");
    if(row.calculator) {
      const calc=row.calculator, value=windowEstimate(row,start,end);
      from.parentElement.firstChild.textContent="From "+fmt(row.x[start])+" · "+row.xlabel;
      to.parentElement.firstChild.textContent="To "+fmt(row.x[end])+" · "+row.xlabel;
      estimate.textContent=calc.title+" = "+fmt(value)+" "+calc.unit;
      estimate.dataset.value=String(value);
      caveat.textContent=(calc.kind==="paired"?"Difference of endpoint drifts divided by the force separation. ":
        "Least-squares line through the selected mean curve. ")+
        "Browser estimate for the selected case only. Any reported SE belongs to the original window.";
    }
  }
  chosen.addEventListener("change",selectCase);
  for (const x of [compare,view,arrows,trail,band,wide]) x.addEventListener("change",change);
  frame.addEventListener("input",()=>{stop();change();});
  from.addEventListener("input",()=>{if(+from.value>=+to.value) to.value=+from.value+1;change();});
  to.addEventListener("input",()=>{if(+to.value<=+from.value) from.value=+to.value-1;change();});
  document.addEventListener("visibilitychange",()=>{ if(document.hidden)stop(); });
  selectPanel(0);
  board.hidden=false;
  host.classList.add("ready");
  const fallback=host.querySelector(".board-fallback");
  const show=button(board,"Show static readings",()=> {
    const visible=fallback.classList.toggle("show");
    show.textContent=visible?"Hide static readings":"Show static readings";
    if(visible) fallback.scrollIntoView({block:"start"});
    else if(fallback.querySelector(":target"))location.hash=host.id;
  });
  show.classList.add("toggle-readings");
  };
  document.querySelectorAll("script.panel-data").forEach(start);
  const reveal = () => {
    const target=document.getElementById(location.hash.slice(1));
    const fallback=target?.closest(".board-fallback");
    if (fallback) {
      fallback.classList.add("show");
      const button=fallback.parentNode.querySelector(".board button.toggle-readings");
      if (button && button.textContent==="Show static readings") button.textContent="Hide static readings";
      target.scrollIntoView({block:"start"});
    }
  };
  window.addEventListener("hashchange",reveal);
  reveal();
})();

