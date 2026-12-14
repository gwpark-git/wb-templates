"""Private, static GitHub Markdown companion from the checked Quarto source."""
import base64
import json
from pathlib import Path
import re
import shutil
import tempfile

from .. import pandoc
from ..policy import command, canonical, digest
from .extract import convert, need, image_blob, _static_svg

# Only regenerated passive diagrams enter this page, as base64 image data.
# No Notebook markup, origin, style or code is interpolated.
SNAPSHOT = """<!doctype html><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline'">
<img src="data:image/svg+xml;base64,%s">
<script>
window.onload=()=>{
 const img=document.images[0], canvas=document.createElement('canvas');
 const scale=Math.min(2,2400/Math.max(img.naturalWidth,img.naturalHeight));
 canvas.width=Math.round(img.naturalWidth*scale);
 canvas.height=Math.round(img.naturalHeight*scale);
 const ctx=canvas.getContext('2d');
 ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
 ctx.drawImage(img,0,0,canvas.width,canvas.height);
 document.body.textContent=canvas.toDataURL('image/png');
}
</script>"""


def _png(raw, chromium):
    exe=shutil.which(chromium or "chromium")
    need(exe and Path(exe).is_absolute(),"github_browser","Select local Chromium for diagram export.")
    with tempfile.TemporaryDirectory(prefix="wb-diagram-") as directory:
        root=Path(directory)
        page=root/"figure.html"
        page.write_text(SNAPSHOT % base64.b64encode(_static_svg(raw)).decode(),encoding="utf-8")
        result=command([exe,"--headless","--disable-gpu","--disable-dev-shm-usage",
                        "--disable-background-networking","--disable-component-update","--disable-default-apps",
                        "--disable-extensions","--no-first-run","--disable-sync","--no-proxy-server",
                        "--host-resolver-rules=MAP * ~NOTFOUND","--user-data-dir="+str(root/"user"),
                        "--dump-dom",page.as_uri()],cwd=root,timeout=30)
        match=re.search(r"<body>data:image/png;base64,([A-Za-z0-9+/=]+)</body>",result.stdout)
        need(match,"diagram_export","The selected diagram could not be converted to PNG.")
        saved={}
        name=image_blob("image/png",match[1],saved)
        return name,saved[name]


def write_readme(quarto, body, files, target, title, chromium):
    """Reuse the generated QMD and selected assets. Never open references from the text."""
    def parse(text,fmt):
        return json.loads(convert(quarto,text,fmt,"json"))
    doc=parse(body,"markdown-implicit_figures+tex_math_dollars-smart-citations-latex_macros")
    doc["meta"]={}
    # Parse the publisher's presentation fragments together, retaining saved
    # code and outputs. Remove the page navigation and duplicated query text.
    parts=[]
    fragments=[]
    for node in doc["blocks"]:
        if node["t"]!="RawBlock":
            parts.append(node)
            continue
        markup=node["c"][1].strip()
        if markup.startswith(('<a class="credit"', '<a class="back"', '<details class="local-toc"',
                              '<span class="display-anchor"', '<span class="equation-anchor"')):
            continue
        markup=re.sub(r'<details><summary>(?:Exact saved source|Reading text without documentation cues)</summary>.*?</details>',"",markup,flags=re.S)
        parts.append(len(fragments))
        fragments.append('<div id="wb-chunk-'+str(len(fragments))+'">'+markup+'</div>')
    converted=parse("\n".join(fragments),"html+native_divs")["blocks"] if fragments else []
    need(len(converted)==len(fragments) and all(b["t"]=="Div" and b["c"][0][0]=="wb-chunk-"+str(i)
         for i,b in enumerate(converted)),"github_blocks","A saved fragment changed during Markdown conversion.")
    blocks=[dict(t="Header",c=[1,["",[],[]],[dict(t="Str",c=title)]])]
    for part in parts:
        blocks.extend(converted[part]["c"][1] if isinstance(part,int) else [part])
    doc["blocks"]=blocks
    mapped={}
    ordered=[]
    for node in pandoc.walk(blocks):
        kind=node.get("t")
        if kind=="Image":
            dest=node["c"][-1]
            name=dest[0]
            need(name in files and re.fullmatch(r"assets/saved-[a-f0-9]{64}\.(svg|png|jpg)",name),
                 "github_image","Expected a selected local figure.")
            if name not in mapped:
                if name.endswith(".svg"):
                    leaf,raw=_png(files[name],chromium)
                    mapped[name]="assets/"+leaf
                    files[mapped[name]]=raw
                    (target/"assets").mkdir(exist_ok=True)
                    (target/mapped[name]).write_bytes(raw)
                else:
                    mapped[name]=name
            dest[0]=mapped[name]
            node["c"][0]=["",[],[]]
            ordered.append(dest[0])
        elif kind=="Link" and node["c"][-1][0].startswith("#"):
            node.update(t="Span",c=[["",[],[]],node["c"][1]])
        elif kind in ("RawBlock","RawInline"):
            node.update(t="Str" if kind=="RawInline" else "Plain",c="" if kind=="RawInline" else [])
    md=convert(quarto,canonical(doc),"json","gfm-raw_html","--wrap=none")
    result=parse(md,"gfm")
    refs=[n["c"][-1][0] for n in pandoc.walk(result["blocks"]) if n.get("t")=="Image"]
    need(refs==ordered,"github_image","A Markdown image was lost or reordered.")
    (target/"README.md").write_text(md,encoding="utf-8")
    return dict(images=ordered,sha256=digest(md))
