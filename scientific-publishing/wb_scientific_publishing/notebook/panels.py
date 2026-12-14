"""A small data-only interface for saved series, optional windows and particle tracks.

The scientific owner defines the preparation, units, observations and interpretation.
The publisher accepts numbers and text. It never imports an adapter by name.
"""
from __future__ import annotations

import base64
import math
import struct
from html import escape
from pathlib import Path
from .extract import SHA, need
from .plan import text
from ..policy import canonical

PALETTE = ("#006963","#ac4423","#4453a3","#89601b","#5c8143","#aa467b")


def check(ok):
    need(ok, "invalid_panel", "Invalid saved panel data, labels, dimensions or source binding.")


def fields(row, required, optional=""):
    check(isinstance(row,dict) and set(required.split())<=set(row)<=set((required+" "+optional).split()))


def number(value):
    return type(value) in (float,int) and math.isfinite(value) and abs(value)<1e100


def values(row, length):
    check(isinstance(row,list) and len(row)==length and all(number(x) for x in row))


def coordinates(motion):
    """x,y,z for tracer then particles, tightly packed little-endian binary32."""
    size = len(motion["contacts"])*motion["particles"]*3
    check(0 < size <= 3_000_000 and isinstance(motion["positions"],str))
    raw = base64.b64decode(motion["positions"],validate=True)
    check(len(raw)==size*4)
    for (x,) in struct.iter_unpack("<f",raw):
        check(math.isfinite(x))
    return raw


def validate_panel(board, inv):
    fields(board,"schema cell source_sha256 artifact_sha256 title panels")
    cell=inv["cells"].get(board["cell"])
    check(board["schema"]=="wb.notebook.panels.v1" and cell and cell["kind"]=="code"
          and cell["sha256"]==board["source_sha256"] and SHA.fullmatch(board["artifact_sha256"])
          and text(board["title"]) and isinstance(board["panels"],list) and 1<=len(board["panels"])<=8)
    for panel in board["panels"]:
        fields(panel,"name note initial cases","compare")
        cases=panel["cases"]
        check(text(panel["name"]) and text(panel["note"],2000) and isinstance(cases,list)
              and 1<=len(cases)<=256 and type(panel["initial"]) is int and 0<=panel["initial"]<len(cases))
        groups=panel.get("compare",[])
        check(isinstance(groups,list) and len(groups)<=5 and len(set(groups))==len(groups)
              and all(text(s,72) for s in groups))
        kinds=set()
        for row in cases:
            fields(row,"label caption x xlabel axes","groups motion calculator")
            check(text(row["label"]) and text(row["caption"],1600) and text(row["xlabel"])
                  and isinstance(row["x"],list) and 2 <= len(row["x"])<=8192
                  and isinstance(row["axes"],list) and 1<=len(row["axes"])<=4)
            n=len(row["x"])
            values(row["x"],n)
            check(all(a<b for a,b in zip(row["x"],row["x"][1:])))
            check(isinstance(row.get("groups",{}),dict) and (not groups or "groups" in row)
                  and all(k in row["groups"] for k in groups)
                  and all(text(k,72) and text(v,120) for k,v in row.get("groups",{}).items()))
            kinds.add("motion" in row)
            for axis in row["axes"]:
                fields(axis,"title unit lines","marks limit")
                check(text(axis["title"]) and text(axis["unit"]) and isinstance(axis["lines"],list)
                      and 1<=len(axis["lines"])<=6)
                values(axis.get("marks",[]),len(axis.get("marks",[])))
                if "limit" in axis:
                    check(number(axis["limit"]) and row["x"][0]<axis["limit"]<=row["x"][-1])
                for line in axis["lines"]:
                    fields(line,"name y","se dots")
                    check(text(line["name"]) and type(line.get("dots",False)) is bool)
                    values(line["y"],n)
                    if "se" in line:
                        values(line["se"],n)
                        check(min(line["se"])>=0)
            if "motion" in row:
                m=row["motion"]
                fields(m,"particles box radius positions contacts description")
                check(not groups and "calculator" not in row and text(m["description"],600)
                      and type(m["particles"]) is int and 2<=m["particles"]<=12000
                      and number(m["box"]) and number(m["radius"]) and 0<m["radius"]<m["box"]/2
                      and isinstance(m["contacts"],list) and len(m["contacts"])==n)
                for contact in m["contacts"]:
                    fields(contact,"index message pair direction")
                    check(type(contact["index"]) is int and -1<=contact["index"]<m["particles"]
                          and text(contact["message"]))
                    values(contact["pair"],6)
                    values(contact["direction"],2)
                coordinates(m)
            if "calculator" in row:
                calc=row["calculator"]
                fields(calc,"kind start end divisor title unit")
                check(calc["kind"] in ("slope","paired") and
                      all(type(calc[x]) is int for x in ("start","end")) and
                      0<=calc["start"]<calc["end"]<n and number(calc["divisor"]) and calc["divisor"]>0
                      and text(calc["title"]) and text(calc["unit"])
                      and (calc["kind"]!="paired" or len(row["axes"][0]["lines"])==2))
        check(len(kinds)==1)
        if groups:
            # One comparison changes only the named independent factor.
            signature=lambda v:[(a["title"],a["unit"],a.get("limit")) for a in v["axes"]]
            check(all(set(v["groups"])==set(cases[0]["groups"]) and v["x"]==cases[0]["x"]
                      and signature(v)==signature(cases[0]) and all(len(a["lines"])==1 for a in v["axes"]) for v in cases))
            check(len({canonical(v["groups"]) for v in cases})==len(cases))
    return board


def encoded_data(board):
    # Raw-text script elements do not process HTML entities.
    return canonical({key:board[key] for key in ("panels","title")}).replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")


def render_script():
    return (Path(__file__).parent.parent/"templates/notebook.js").read_text(encoding="utf-8")


def _figure(row, axis):
    """Small labelled no-script chart from the exact selected numeric series."""
    x = row["x"]
    xmax = axis.get("limit", x[-1])
    indices=[i for i,t in enumerate(x) if t<=xmax]
    series=axis["lines"]
    low=min(line["y"][i] for line in series for i in indices)
    high=max(line["y"][i] for line in series for i in indices)
    pad=(high-low)*.08 or 1
    low,high=low-pad,high+pad
    sx=lambda t: 76+420*(t-x[0])/(xmax-x[0])
    sy=lambda y: 12+158*(high-y)/(high-low)
    chunks=['<svg viewBox="0 0 520 208" role="img" aria-label="'+escape(axis["title"])+'">']
    for i in range(4):
        y=low+(high-low)*i/3
        chunks.append(f'<path d="M76 {sy(y):.2f}h420" stroke="#d3dddb"/><text x="69" y="{sy(y)+4:.2f}" text-anchor="end">{y:.3g}</text>')
    for i in range(5):
        t=x[0]+(xmax-x[0])*i/4
        chunks.append(f'<text x="{sx(t):.2f}" y="193" text-anchor="middle">{t:.4g}</text>')
    for m in axis.get("marks",[]):
        if x[0]<=m<=xmax:
            chunks.append(f'<path stroke="#81908b" stroke-dasharray="4 4" d="M{sx(m):.2f} 12v158"/>')
    legend=[]
    for j,line in enumerate(series):
        color=PALETTE[j]
        legend.append('<span style="color:'+color+'">'+escape(line["name"])+'</span>')
        if line.get("dots"):
            for i in indices[::3]:
                chunks.append(f'<circle cx="{sx(x[i]):.2f}" cy="{sy(line["y"][i]):.2f}" r="2.8" stroke="{color}" fill="none"/>')
        else:
            points=" ".join(f"{sx(x[i]):.2f},{sy(line['y'][i]):.2f}" for i in indices)
            chunks.append(f'<polyline points="{points}" stroke="{color}" stroke-width="2.5" fill="none"/>')
    chunks.append("</svg>")
    return ('<figure><strong>'+escape(axis["title"])+' · '+escape(axis["unit"])+'</strong>'+
            "".join(chunks)+'<figcaption>'+escape(row["xlabel"])+' &nbsp; / &nbsp; '+
            " · ".join(legend)+'</figcaption></figure>')


def _track(row):
    m=row["motion"]
    count=m["particles"]
    xyz=struct.unpack_from("<"+str(count*3)+"f",coordinates(m),count*12)
    length=m["box"]
    delta=lambda x:(x/length-round(x/length))*340
    chunks=['<svg viewBox="0 0 360 360" role="img" aria-label="Tracer-centered xy projection">',
            '<rect x="10" y="10" width="340" height="340" stroke="#a1b6b0" fill="#f3f6f1"/>',
            f'<circle cx="180" cy="180" r="{340*m["radius"]/length:.2f}" stroke="#869a99" stroke-dasharray="4 4" fill="none"/>']
    for i in range(1,count):
        a,b=180+delta(xyz[i*3]-xyz[0]),180-delta(xyz[i*3+1]-xyz[1])
        chunks.append(f'<circle cx="{a:.2f}" cy="{b:.2f}" r="1.7" fill="#006963" opacity=".58"/>')
    chunks.append('<circle cx="180" cy="180" r="6" fill="#ac4423"/></svg>')
    return ('<figure><strong>Tracer-centered xy projection</strong>'+''.join(chunks)+
            f'<figcaption>Frame 1 · {row["x"][1]:.3g} ps · width {length:.4g} nm. '+escape(m["description"])+'</figcaption></figure>')


def panel_html(board, view, suffix="", indexes=None):
    """The full fallback is the default until the checked script draws its first frame."""
    fallback=[]
    for panel in board["panels"]:
        for selected in panel.get("_print",[panel["initial"]]):
            row=panel["cases"][selected]
            def captioned(chart,name):
                if not indexes:
                    return chart
                key,label=indexes.figure(name+" · "+row["label"])
                return chart.replace('<figure>','<figure id="'+key+'">',1).replace(
                    '<figcaption>','<figcaption><b>'+escape(label)+'</b><br>',1)
            charts=captioned(_track(row),"Tracer projection") if "motion" in row else ""
            charts+="".join(captioned(_figure(row,a),a["title"]) for a in row["axes"])
            fallback.append('<article><strong>'+escape(panel["name"])+'</strong><p>'+escape(row["label"])+
                            '</p><div class="saved-charts">'+charts+'</div><p>'+escape(row["caption"])+'</p><p>'+
                            escape(panel["note"])+'</p></article>')
    static = ('<div class="board-fallback"><b>Static readings · reconstructed from saved data</b>'
              '<p>Lines trace saved values. These previews omit uncertainty bands. Only the interactive edition can change settings.</p>'+
              "".join(fallback)+'</div>')
    active = ""
    if view=="interactive":
        active='<div class="board" hidden></div>'
    return ('<div class="explorer" id="measurement-view'+suffix+'"><div class="eyebrow">Saved data · '+
            board["artifact_sha256"][:12]+'</div><h3>'+escape(board["title"])+'</h3>'+static+active+'</div>').replace('><','>\n<')



def panel_assets(boards):
    # Keep a long data payload out of the editable QMD. It stays bound to
    # the fixed template and is embedded locally in the resulting HTML.
    tags = "".join('<script type="application/json" class="panel-data" id="panel-measurements'+
                   ("" if i==0 else "-"+str(i+1))+'">'+encoded_data(b)+'</script>\n'
                   for i,b in enumerate(boards))
    return (tags+'<script>'+render_script()+'</script>\n').encode()
