"""Reviewed Quarto layout adaptation; no alternate document compiler.

Call only on a separate editable project after the existing publisher generates
the source plan/package. Canonical knowledge and the managed package stay intact.
"""
from __future__ import annotations

from html import escape
from io import BytesIO
import copy
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).parent
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
for prefix, uri in (("a", A), ("p", P), ("r", R),
                    ("mc", "http://schemas.openxmlformats.org/markup-compatibility/2006"),
                    ("a14", "http://schemas.microsoft.com/office/drawing/2010/main"),
                    ("m", "http://schemas.openxmlformats.org/officeDocument/2006/math")):
    ET.register_namespace(prefix, uri)
NS = {"a": A, "p": P}
WIDTH, HEIGHT = 12192000, 6858000


def sha(path):
    """Record the SHA-256 of one selected presentation file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_zip(path, members):
    """Serialize the prepared Open XML members with ZIP compression."""
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)


def _reference(path, quarto):
    # Pandoc owns its stock master/layouts. No project deck is copied.
    """Construct the local reference PowerPoint geometry from the selected Quarto distribution."""
    raw = subprocess.run([str(quarto), "pandoc", "--print-default-data-file", "reference.pptx"],
                         capture_output=True, check=True, timeout=30).stdout
    with ZipFile(BytesIO(raw)) as z:
        members = {n: z.read(n) for n in z.namelist()}
    for name in list(members):
        if not name.endswith(".xml"):
            continue
        if name == "ppt/presentation.xml":
            root = ET.fromstring(members[name])
            root.find(f"{{{P}}}sldSz").attrib.update(cx=str(WIDTH), cy=str(HEIGHT), type="screen16x9")
        elif name.startswith("ppt/theme/"):
            root = ET.fromstring(members[name])
            for el in root.findall(".//a:majorFont/a:latin", NS) + root.findall(".//a:minorFont/a:latin", NS):
                el.set("typeface", "DejaVu Sans")
            for key, value in (("accent1", "246B70"), ("accent2", "BA8A4C"), ("dk2", "18343B"), ("lt2", "F8F7F2")):
                el = root.find(f".//a:clrScheme/a:{key}/a:srgbClr", NS)
                if el is not None:
                    el.set("val", value)
        elif name.startswith(("ppt/slideLayouts/", "ppt/slideMasters/")):
            root = ET.fromstring(members[name])
            cs = root.find("p:cSld", NS)
            if cs is not None:
                bg = cs.find("p:bg", NS)
                if bg is not None:
                    cs.remove(bg)
                bg = ET.Element(f"{{{P}}}bg")
                props = ET.SubElement(bg, f"{{{P}}}bgPr")
                ET.SubElement(ET.SubElement(props, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr", val="F8F7F2")
                ET.SubElement(props, f"{{{A}}}effectLst")
                cs.insert(0, bg)
            for shape in root.findall(".//p:sp", NS):
                ph = shape.find(".//p:ph", NS)
                kind = ph.get("type", "body") if ph is not None else "other"
                if kind in ("title", "ctrTitle"):
                    geom = (594360, 548640 if kind == "title" else 1371600, 11003280, 960120)
                elif kind == "subTitle":
                    geom = (594360, 2606040, 10515600, 1645920)
                elif kind in ("body", "obj"):
                    geom = (594360, 1706880, 11003280, 4343400)
                else:
                    geom = None
                if geom:
                    sppr = shape.find("p:spPr", NS)
                    if sppr is None:
                        sppr = ET.SubElement(shape, f"{{{P}}}spPr")
                    old = sppr.find("a:xfrm", NS)
                    if old is not None:
                        sppr.remove(old)
                    xf = ET.SubElement(sppr, f"{{{A}}}xfrm")
                    ET.SubElement(xf, f"{{{A}}}off", x=str(geom[0]), y=str(geom[1]))
                    ET.SubElement(xf, f"{{{A}}}ext", cx=str(geom[2]), cy=str(geom[3]))
                for el in shape.findall(".//a:defRPr", NS):
                    el.set("sz", "3000" if kind in ("title", "ctrTitle") else "2200")
                    ET.SubElement(ET.SubElement(el, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr", val="18343B")
                    ET.SubElement(el, f"{{{A}}}latin", typeface="DejaVu Sans")
            for el in root.findall(".//p:txStyles//a:defRPr", NS):
                el.set("sz", "2200")
        else:
            continue
        members[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    _write_zip(path, members)


def prepare_layout(project, *, sections, deck_title, quarto, footer="wb Docs"):
    """Apply local always-visible outline + paired theme to generated QMD copy.

    Sections contain label, target (first slide ID), and slide_ids. The caller
    derives IDs from the source-located publication plan; no content is inferred.
    """
    project = Path(project)
    qmd = project / "publication.qmd"
    source = qmd.read_text()
    match = re.match(r"^---\n(.*?)\n---\n", source, re.S)
    if not match:
        raise ValueError("Expected publisher JSON frontmatter")
    meta = json.loads(match[1])
    body = source[match.end():]
    used = set()
    for i, section in enumerate(sections):
        if not section["slide_ids"] or section["target"] not in section["slide_ids"]:
            raise ValueError("Outline target must be an included slide")
        for slide in section["slide_ids"]:
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", slide) or slide in used:
                raise ValueError("Invalid/duplicate source slide ID")
            used.add(slide)
            pattern = rf"(^## .*\{{#{re.escape(slide)})([^}}]*)(\}})"
            body, count = re.subn(pattern, rf'\1\2 data-part="{i}"\3', body, count=1, flags=re.M)
            if count != 1:
                raise ValueError("Missing generated source slide: " + slide)
    fmt = meta["format"]
    if set(fmt) != {"revealjs", "pptx"}:
        raise ValueError("Paired Reveal.js and PPTX are required")
    fmt["revealjs"].update({"theme": ["default", "documentation.scss"], "width": 1280,
        "height": 720, "margin": .04, "center": False, "transition": "none", "hash": True,
        "history": True, "slide-number": "c/t", "controls": True, "controls-layout": "bottom-right", "menu": False,
        "progress": True, "auto-stretch": False, "include-after-body": "outline.html", "footer": footer})
    fmt["pptx"].update({"reference-doc": "reference.pptx"})
    meta["html-math-method"] = "mathml"
    qmd.write_text("---\n" + json.dumps(meta, ensure_ascii=False, indent=2) + "\n---\n" + body)
    shutil.copyfile(HERE / "documentation.scss", project / "documentation.scss")
    _reference(project / "reference.pptx", quarto)
    items = "".join(f'<li><a href="#/{escape(s["target"], quote=True)}" data-part="{i}">{i+1:02d} · {escape(s["label"])}</a></li>' for i, s in enumerate(sections))
    outline = '<aside id="wb-outline"><nav aria-labelledby="wb-outline-title"><h2 id="wb-outline-title">On this page</h2><ul>' + items + '</ul><p class="position" aria-live="polite"></p></nav></aside>\n'
    outline += '''<script>(function(){"use strict";
function attach(){const r=window.Reveal,box=document.getElementById('wb-outline');if(!r||!box)return;
const links=Array.from(box.querySelectorAll('a')),position=box.querySelector('.position');
function update(){const s=r.getCurrentSlide(),part=s&&s.dataset.part;
links.forEach(a=>{if(part!==undefined&&a.dataset.part===part)a.setAttribute('aria-current','step');else a.removeAttribute('aria-current');});
const all=r.getSlides();position.textContent='Position '+(all.indexOf(s)+1)+' / '+all.length;}
links.forEach(a=>a.addEventListener('click',e=>{e.preventDefault();const target=document.getElementById(a.hash.slice(2));if(target){const i=r.getIndices(target);r.slide(i.h,i.v);}}));
r.on('slidechanged',update);update();r.layout();}
function boot(){if(!window.Reveal)return;if(window.Reveal.isReady())attach();else window.Reveal.on('ready',attach);}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
})();</script>\n'''
    (project / "outline.html").write_text(outline)
    receipt = {"schema": "wb.documentation.presentation-layout.v1", "title": deck_title,
        "sections": sections, "footer": footer, "always_visible_outline": True,
        "workflow": "Existing publisher generation, then explicit reviewed manual Quarto design copy",
        "inputs": {n: sha(project / n) for n in ("publication.qmd", "documentation.scss", "outline.html", "reference.pptx")}}
    return receipt


def postprocess_pptx(path, *, section_labels, footer="wb Docs"):
    """Add editable native section/footer text after Pandoc's PPTX generation."""
    path = Path(path)
    before = sha(path)
    with ZipFile(path) as z:
        members = {n: z.read(n) for n in z.namelist()}
    slides = sorted((n for n in members if re.fullmatch(r"ppt/slides/slide[0-9]+.xml", n)),
                    key=lambda n: int(re.search(r"slide(\d+)", n)[1]))
    if len(slides) != len(section_labels):
        raise ValueError("Source-to-output slide count changed")

    def geom(shape, x, y, w, h):
        """Write shape offset and extent in Open XML English Metric Units."""
        props = shape.find("p:spPr", NS)
        if props is None:
            props = shape.find("p:xfrm", NS)
            if props is None:
                props = ET.SubElement(shape, f"{{{P}}}spPr")
        xf = props if props.tag == f"{{{P}}}xfrm" else props.find("a:xfrm", NS)
        if xf is None:
            xf = ET.SubElement(props, f"{{{A}}}xfrm")
        for old in list(xf):
            xf.remove(old)
        ET.SubElement(xf, f"{{{A}}}off", x=str(int(x)), y=str(int(y)))
        ET.SubElement(xf, f"{{{A}}}ext", cx=str(int(w)), cy=str(int(h)))

    def text_style(shape, size, *, color="18343B", bold=False, space=900):
        """Apply the selected font size, color and spacing to text runs."""
        for body in shape.findall(".//p:txBody", NS) + shape.findall(".//a:tc/a:txBody", NS):
            bp = body.find("a:bodyPr", NS)
            if bp is not None:
                bp.attrib.update(wrap="square", anchor="t", lIns="0", rIns="0", tIns="0", bIns="0")
            for para in body.findall("a:p", NS):
                pp = para.find("a:pPr", NS)
                if pp is None:
                    pp = ET.Element(f"{{{A}}}pPr")
                    para.insert(0, pp)
                pp.set("algn", "l")
                for old in pp.findall("a:spcAft", NS):
                    pp.remove(old)
                ET.SubElement(ET.SubElement(pp, f"{{{A}}}spcAft"), f"{{{A}}}spcPts", val=str(space))
            for run in body.findall(".//a:r", NS):
                rp = run.find("a:rPr", NS)
                if rp is None:
                    rp = ET.Element(f"{{{A}}}rPr")
                    run.insert(0, rp)
                rp.set("sz", str(size))
                if bold:
                    rp.set("b", "1")
                for old in rp.findall("a:solidFill", NS) + rp.findall("a:latin", NS):
                    rp.remove(old)
                ET.SubElement(ET.SubElement(rp, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr", val=color)
                ET.SubElement(rp, f"{{{A}}}latin", typeface="DejaVu Sans")

    for i, (name, label) in enumerate(zip(slides, section_labels)):
        root = ET.fromstring(members[name])
        tree = root.find("p:cSld/p:spTree", NS)
        # Pandoc emits OfficeMath inside a14-only mc:Choice without a fallback.
        # Preserve that editable OfficeMath for Office, and supply native editable
        # text for readers (including this LibreOffice) that ignore a14. Only
        # simple run-only notation is linearized; complex equations are refused.
        mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
        mn = "http://schemas.openxmlformats.org/officeDocument/2006/math"
        a14 = "http://schemas.microsoft.com/office/drawing/2010/main"
        for alt in tree.findall(f"{{{mc}}}AlternateContent"):
            choice = alt.find(f"{{{mc}}}Choice")
            if choice is None or alt.find(f"{{{mc}}}Fallback") is not None:
                continue
            fallback = ET.Element(f"{{{mc}}}Fallback")
            for child in choice:
                cloned = copy.deepcopy(child)
                for para in cloned.findall(".//a:p", NS):
                    for math in list(para):
                        if math.tag != f"{{{a14}}}m":
                            continue
                        for eq in math.findall(f".//{{{mn}}}oMath"):
                            if any(x.tag != f"{{{mn}}}r" for x in eq):
                                raise ValueError("Complex OfficeMath needs a separately reviewed native fallback")
                        linear = "".join(x.text or "" for x in math.findall(f".//{{{mn}}}t"))
                        run = ET.Element(f"{{{A}}}r")
                        ET.SubElement(run, f"{{{A}}}rPr", sz="2300")
                        ET.SubElement(run, f"{{{A}}}t").text = linear
                        offset = list(para).index(math)
                        para.remove(math)
                        para.insert(offset, run)
                fallback.append(cloned)
            alt.append(fallback)
        pictures = tree.findall("p:pic", NS)
        tables = tree.findall("p:graphicFrame", NS)
        bodies = []
        for shape in tree.findall(".//p:sp", NS):
            ph = shape.find("p:nvSpPr/p:nvPr/p:ph", NS)
            kind = ph.get("type", "body") if ph is not None else "body"
            nv = shape.find("p:nvSpPr/p:cNvPr", NS)
            title = kind in ("title", "ctrTitle")
            if title:
                geom(shape, 594360, 1371600 if i == 0 else 457200, 11003280, 1280160 if i == 0 else 1051560)
                text_style(shape, 3600 if i == 0 else 3200, bold=True)
            elif kind == "subTitle":
                geom(shape, 594360, 2926080, 11003280, 1554480)
                text_style(shape, 2300, color="526E71")
            elif nv is not None and nv.get("name", "").startswith("TextBox") and pictures:
                geom(shape, 777240, 5669280, 10607040, 548640)
                text_style(shape, 1500, color="607276", space=0)
            else:
                bodies.append(shape)
                geom(shape, 594360, 1706880, 11003280, 4343400)
                text_style(shape, 2300)
        for picture in pictures:
            xf = picture.find("p:spPr/a:xfrm", NS)
            ext = xf.find("a:ext", NS)
            ratio = int(ext.get("cx")) / int(ext.get("cy"))
            w = min(10607040, 3108960 * ratio)
            h = w / ratio
            geom(picture, (WIDTH-w)/2, 2377440, w, h)
        if pictures:
            for shape in bodies:
                geom(shape, 594360, 1615440, 11003280, 548640)
                text_style(shape, 2100, space=0)
        for table in tables:
            top = 2377440 if bodies else 1706880
            geom(table, 594360, top, 11003280, 3779520)
            grid = table.findall(".//a:tblGrid/a:gridCol", NS)
            if len(grid) == 2:
                grid[0].set("w", "3961181")
                grid[1].set("w", "7042099")
            rows = table.findall(".//a:tr", NS)
            for j, row in enumerate(rows):
                row.set("h", "411480" if j == 0 else "640080")
            text_style(table, 2100, space=0)
            if rows:
                text_style(rows[0], 2100, color="FFFFFF", bold=True, space=0)
            if bodies:
                for shape in bodies:
                    geom(shape, 594360, 1615440, 11003280, 548640)
                    text_style(shape, 1900, space=0)
        sid = max(int(x.get("id", "0")) for x in root.findall(".//p:cNvPr", NS)) + 1
        shape = ET.SubElement(tree, f"{{{P}}}sp")
        nv = ET.SubElement(shape, f"{{{P}}}nvSpPr")
        ET.SubElement(nv, f"{{{P}}}cNvPr", id=str(sid), name="Documentation section label")
        ET.SubElement(nv, f"{{{P}}}cNvSpPr", txBox="1")
        ET.SubElement(nv, f"{{{P}}}nvPr")
        props = ET.SubElement(shape, f"{{{P}}}spPr")
        xf = ET.SubElement(props, f"{{{A}}}xfrm")
        ET.SubElement(xf, f"{{{A}}}off", x="594360", y="6423660")
        ET.SubElement(xf, f"{{{A}}}ext", cx="11003280", cy="274320")
        tx = ET.SubElement(shape, f"{{{P}}}txBody")
        ET.SubElement(tx, f"{{{A}}}bodyPr", wrap="none", lIns="0", tIns="0", rIns="0", bIns="0")
        ET.SubElement(tx, f"{{{A}}}lstStyle")
        para = ET.SubElement(tx, f"{{{A}}}p")
        run = ET.SubElement(para, f"{{{A}}}r")
        rp = ET.SubElement(run, f"{{{A}}}rPr", sz="1100")
        ET.SubElement(ET.SubElement(rp, f"{{{A}}}solidFill"), f"{{{A}}}srgbClr", val="637476")
        ET.SubElement(rp, f"{{{A}}}latin", typeface="DejaVu Sans")
        ET.SubElement(run, f"{{{A}}}t").text = f"{footer}     {label}     {i+1:02d} / {len(slides):02d}"
        members[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    _write_zip(path, members)
    return {"before_sha256": before, "sha256": sha(path), "slides": len(slides),
            "editable_section_labels": True, "labels": section_labels}
