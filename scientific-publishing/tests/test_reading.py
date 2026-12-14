"""Reading boundaries in an isolated synthetic workspace. No generated code is run."""
import base64
import copy
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_notebook import cell, read, EX, Q
from wb_scientific_publishing import Scope, PublicationError
from wb_scientific_publishing.policy import digest
from wb_scientific_publishing.notebook import extract
from wb_scientific_publishing.notebook import editorial, conventions, pages
from wb_scientific_publishing.notebook.registers import normalize_enclosures
from wb_scientific_publishing.notebook.service import document


class Conventions(unittest.TestCase):
    def test_candidate_or_explicit_label(self):
        for value in ("JD","Mira","연구자"):
            self.assertTrue(conventions.matches(value,value))
        self.assertTrue(conventions.matches("KL"))
        for value in ("DOC","URL","A","Figure","API","New rate"):
            self.assertFalse(conventions.matches(value))
        self.assertFalse(conventions.matches("JD","JL"))

    def test_python_cues_outside_literals(self):
        text = 's="""\n# DOC: literal\n"""\nx=4 # DOC: inline\n# DOC:\n# Show the first two curves\n# Request: Why?\n'
        kept,cues=conventions.read_cues("code",text,"python")
        self.assertEqual(len(cues),1)
        self.assertEqual(cues[0]["text"],"Show the first two curves")
        self.assertIn("literal",kept)
        self.assertIn("# Request: Why?",kept)
        self.assertIn("# DOC: inline",kept)
        self.assertEqual(conventions.read_cues("code",text,"unknown"),(text,[]))

    def test_structural_cues(self):
        text = "~~~\n# DOC: example\n~~~\n    # DOC: code\n<div>\n# DOC: html\n</div>\n$$\n# DOC: math\n$$\n<!-- # DOC: Page: Limits -->"
        kept,cues=conventions.read_cues("markdown",text,"python")
        self.assertEqual([(i["action"],i["text"]) for i in cues],[("page","Limits")])
        self.assertEqual(kept.count("# DOC:"),4)
        kept,cues=conventions.read_cues("markdown","# DOC:\nCompare the first three fits.\n\n## Discussion","")
        self.assertIn("Discussion",kept)
        self.assertEqual(cues[0]["text"],"Compare the first three fits.")

    def test_reference_not_in_reading_and_unclosed_preserved(self):
        text="# wb-reference:v1 begin\n# wb | # Request: sample\n# wb-reference:v1 end"
        self.assertFalse(conventions.read_cues("code",text,"python")[0].strip())
        self.assertIn("sample",conventions.read_cues("code",text[:-5],"python")[0])

    def test_equation_enclosures(self):
        raw='<menclose notation="box"><menclose notation="box"><mi>x</mi></menclose></menclose><menclose notation="updiagonalstrike">z</menclose>'
        out=normalize_enclosures(raw)
        self.assertEqual(out.count('data-wb-box="1"'),1)
        self.assertIn('notation="updiagonalstrike">z</menclose>',out)
        with self.assertRaises(PublicationError):normalize_enclosures(raw[:-12])

    def test_broken_chapters(self):
        good={"chapter-001.html":'<a href="chapter-002.html#part-a">Read</a>',"chapter-002.html":'<h2 id="part-a">A</h2>'}
        self.assertEqual(pages.check_pages(good),1)
        for bad in ["missing","chapter-002.html#missing","javascript:bad()"]:
            with self.assertRaises(PublicationError):
                pages.check_pages(dict(good, **{"chapter-001.html":'<a href="'+bad+'">Read</a>'}))


@unittest.skipUnless(Q,"Quarto needed for a real document")
class Reading(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.book=self.root/"input.ipynb"
        self.data={"cells":[cell("question","# JD Query · Which slope?"),cell("work","""## Calculation

$$\\boxed{v=2}$$

| t | x |
|---|---|
| 1 | 2 |"""),
            cell("cue","# DOC: Page: Results","code"),cell("result","# Saved\n\nThe slope is two."),
            cell("help","# wb-reference:v1 begin\n# wb | # Request: sample\n# wb-reference:v1 end","code"),
            cell("rule","CONFIDENTIAL RULE")],"nbformat":4,"nbformat_minor":5,"metadata":{}}
        self.data["cells"][-1]["metadata"]={"wb":{"rule":{"version":1,"state":"active"}}}
        self.book.write_text(json.dumps(self.data))
        self.raw=self.book.read_bytes()
        self.inv=extract(Scope([self.root]),self.book,Q)

    def test_edited_tree_refusals(self):
        tree=editorial.compact(self.inv,editorial.draft(self.inv))
        self.assertEqual(tree["sections"][-1]["title"],"Results")
        self.assertEqual(len(tree["sections"]),2)
        proposed=copy.deepcopy(tree)
        proposed["sections"][0]["title"]="How speed changes"
        self.assertEqual(editorial.expand(self.inv,proposed)["sections"][0]["title"],"How speed changes")
        for version in [dict(tree,notebook="wrong"),dict(tree,sections=tree["sections"][1:]),dict(tree,execute=True)]:
            with self.assertRaises(PublicationError):editorial.expand(self.inv,version)
        for fields in [dict(level=4),dict(level=True),dict(cells=[1,2,2]),dict(cells=[1,2,6]),dict(files=["bad"])]:
            changed=copy.deepcopy(tree)
            changed["sections"][0].update(fields)
            with self.assertRaises(PublicationError):editorial.expand(self.inv,changed)

    def test_default_and_chapter_reads(self):
        cfg={"quarto":Q}
        info=document(self.raw,"outline",cfg,name="Reading")
        self.assertEqual(info["review"]["rule_cells_withheld"],1)
        self.assertEqual(info["tree"]["sections"][0]["cells"],[1,2])
        for kind in ("html","pages"):
            result=document(self.raw,kind,cfg,name="Reading")
            raw=base64.b64decode(result["content"])
            self.assertEqual(digest(raw),result["sha256"])
            self.assertFalse(result["executed_cells"])
            if kind=="pages":
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    self.assertEqual(len(z.namelist()),2)
                    docs={n:z.read(n).decode() for n in z.namelist()}
                    self.assertGreater(pages.check_pages(docs),4)
                    html="".join(docs.values())
            else:
                html=raw.decode()
                self.assertNotIn("chapter-001", html)
            self.assertNotIn("CONFIDENTIAL RULE",html)
            self.assertNotIn("wb-reference:v1",html)
            self.assertNotIn('<menclose notation="box"',html)
            self.assertIn('data-wb-box="1"',html)
            self.assertIn("Key Equations",html)
            self.assertIn("User Requests",html)
            self.assertNotIn("<script",html)
        self.assertEqual(self.raw,self.book.read_bytes())

    def test_presets_are_specific_to_the_saved_display(self):
        data=read(EX/"series.ipynb")
        data["cells"].insert(4,cell("cue","# DOC: Plot: 1/1","code"))
        payload=EX/"panel.json"
        preset=dict(panels=[dict(path=str(payload.absolute()),sha256=digest(payload.read_bytes()))])
        cfg=dict(quarto=Q)
        def run():
            return document(json.dumps(data).encode(),"outline",cfg,name="Example",preset=preset)
        self.assertTrue(run()["cues"][0]["status"].startswith("Selected saved view"))
        data["cells"][4]["source"]="# DOC: Plot: 2/7"
        self.assertIn("review",run()["cues"][0]["status"])
        data["cells"][3]["source"]+="\n# revised"
        self.assertFalse(run()["panels"])
        preset["panels"][0]["sha256"]="f"*64
        with self.assertRaises(PublicationError):run()

    @unittest.skipUnless(shutil.which("chromium"),"Local Chromium required")
    def test_print_and_missing_browser_recovery(self):
        with self.assertRaises(PublicationError):
            document(self.raw,"pdf",dict(quarto=Q,chromium="missing-local-wb-browser"),name="Reading")
        value=document(self.raw,"pdf",dict(quarto=Q),name="Reading")
        self.assertGreater(value["checks"]["pdf"]["pages"],0)
        self.assertTrue(base64.b64decode(value["content"]).startswith(b"%PDF-"))
        self.assertEqual(self.raw,self.book.read_bytes())

    def test_bracket_precedence_and_placement(self):
        data={"cells":[cell("top","[DOC] Title: A local reading\n[DOC] Layout: multiple\n[DOC] View: interactive"),
            cell("cue","# [SEC] Initial values","code"),cell("initial","## Begin"),
            cell("remote","<!-- [SEC] @result Measured values -->\n[SEC] @7 Confidence"),
            cell("result","## Data"),cell("orphan","[DOC] Title: Too late\n[SEC] @absent Unknown"),
            cell("limits","## Limits"),cell("gap","[SEC] After blank"),cell("blank",""),cell("tail","End")],
            "nbformat":4,"nbformat_minor":5,"metadata":{}}
        reply=document(json.dumps(data).encode(),"outline",dict(quarto=Q),name="Default")
        self.assertEqual(reply["formatting"],dict(title="A local reading",layout="multiple",view="interactive"))
        self.assertEqual(reply["tree"]["title"],"A local reading")
        self.assertEqual([x["cells"] for x in reply["tree"]["sections"]],[[3],[5],[7],[10]])
        self.assertEqual([x["title"] for x in reply["tree"]["sections"]],
                         ["Initial values","Measured values","Confidence","After blank"])
        places=reply["review"]["placements"]
        self.assertEqual([(i["placement"],i["to_cell"]) for i in places[3:]],
                         [("next",3),("cell-id",5),("cell-number",7),("late",None),("missing",None),("suggested",10)])
        self.assertEqual(len(reply["notices"]),3)
        protected="~~~\n[SEC] example\n~~~\n    [DOC] Title: code\n<div>\n[SEC] x\n</div>\n$$\n[DOC] test\n$$"
        self.assertEqual(conventions.read_cues("markdown",protected,""),(protected,[]))
        quoted='x="""\n# [SEC] not a marker\n"""\n# [SEC] real\n# Request: keep'
        body,cues=conventions.read_cues("code",quoted,"python")
        self.assertEqual([c["text"] for c in cues],["real"])
        self.assertIn("not a marker",body)
        self.assertIn("# Request: keep",body)

    def test_embedded_diagram_in_both_editions(self):
        from urllib.parse import quote
        import subprocess,sys
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="90"><path d="M0 0L40 40" stroke="#123"/></svg>'
        uri="data:image/svg+xml,"+quote(svg,safe="")
        body=f'<img width="160" alt="Path" src="{uri}" />\n\n![Again]({uri})'
        self.data["cells"]=[cell("drawing",body)]
        self.book.write_text(json.dumps(self.data))
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/"edition"
            command=[sys.executable,"-B","-m","wb_scientific_publishing","--quarto",Q,"notebook"]
            subprocess.run(command+["build","--root",str(self.root),"--source",str(self.book),
                           "--output",str(dest),"--github","--pdf"],check=True,stdout=subprocess.PIPE)
            subprocess.run(command+["check","--edition",str(dest)],check=True,stdout=subprocess.PIPE)
            self.assertEqual((dest/"note.html").read_text().count("data:image/svg+xml;base64,"),2)
            self.assertTrue((dest/"note.pdf").read_bytes().startswith(b"%PDF-"))
            md=(dest/"README.md").read_text()
            self.assertEqual(md.count("](assets/saved-"),2)
            self.assertNotIn("data:image",md)
            self.assertEqual(len(list((dest/"assets").glob("*.png"))),1)
            self.assertEqual(read(self.book),self.data)

    def test_no_active_or_external_markdown_images(self):
        from wb_scientific_publishing.notebook.extract import embedded_picture
        for item in ('<script/>','<image href="https://example.invalid/a"/>','<path onload="x"/>',
                     '<rect fill="url(#external)"/>','<foreignObject/>','<style/>'):
            svg='<svg xmlns="http://www.w3.org/2000/svg">'+item+'</svg>'
            src="data:image/svg+xml;base64,"+base64.b64encode(svg.encode()).decode()
            self.assertIsNone(embedded_picture(src,{}))
        for item in ('<img src="file:///not-selected">','<img src="data:image/png;base64,AAAA" onerror="x">'):
            self.assertIsNone(embedded_picture(item,{},markup=True))

    def test_exact_tex_fallback_is_visible_and_checked(self):
        from wb_scientific_publishing.notebook import equations, reader
        data=dict(nbformat=4,nbformat_minor=5,metadata={},cells=[cell("example",r"""
$$x=1$$

$$\begin{array}{c}\text{Start}\\\downarrow\;\text{Stop}}\end{array}$$
<!-- [EQ] eq-path | Path -->

See [path](#eq-path) and $\unknowncontrol{x}$.

$$y=2$$
""")])
        report=document(json.dumps(data).encode(),"html",dict(quarto=Q),name="Example")
        self.assertEqual(report["checks"]["literal_tex"],[2,3])
        self.assertFalse(report["executed_cells"])
        rendered=base64.b64decode(report["content"]).decode()
        self.assertIn('<span id="eq-path" class="wb-tex-display"',rendered)
        self.assertEqual(rendered.count("TeX source (not typeset)"),2)
        rows=[dict(id="eq-a",math=1)]
        raw=('<span class="display-anchor" id="eq-a"></span>'
             '<span class="math display">$$x&lt;y &amp; &lt;script&gt;$$</span>')
        expected=dict(math=["x<y & <script>"],displays=rows,codes=[],heads=[],tables=0,warnings=[])
        text=equations.locate(raw,rows)
        self.assertNotIn("<script>",text)
        reader.verify(text,expected,None,"static")
        with self.assertRaises(PublicationError):
            reader.verify(text.replace("x&lt;y","y&lt;x"),expected,None,"static")
        with self.assertRaises(PublicationError):
            equations.locate(raw.replace("math display","math inline"),rows)

    def test_equation_labels_mathml_and_cross_chapter_reference(self):
        data={"cells":[cell("head","[SEC] Introduction"),
                       cell("entry","See [fit](#eq-fit) or [speed](#eq:speed)."),
                       cell("marker","[PAGE] Results"),
                       cell("equations",r"""$$\boxed{v=2}\label{eq:speed}$$

\[y=2t\]
<!-- [EQ] eq-fit | Model fit -->

$$x=0$$
$$x=0$$

```
<!-- [EQ] eq-fit -->
```""")],"nbformat":4,"nbformat_minor":5,"metadata":{}}
        def render():
            return document(json.dumps(data).encode(),"pages",dict(quarto=Q),name="Reading")
        report=render()
        self.assertEqual(report["checks"]["displays"],4)
        self.assertEqual(report["checks"]["key_equations"],2)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(report["content"]))) as z:
            p1,p2=(z.read(n).decode() for n in z.namelist())
            self.assertIn('chapter-002.html#eq-fit',p1)
            self.assertIn('chapter-002.html#eq:speed',p1)
            self.assertIn('<math id="eq:speed"',p2)
            self.assertIn('<math id="eq-fit"',p2)
            self.assertIn('Model fit',p2)
            for i in ("1","2"):
                self.assertIn('id="eq-'+digest("equations\nx=0\n"+i)[:16]+'"',p2)
            self.assertIn(r'\label{eq:speed}',p2)
        for source in ["$$v=3$$\n<!-- [EQ] eq-fit -->", "<!-- [EQ] eq-alone -->",
                       "$$y=3$$\n<!-- [EQ] not a name -->",r"$$u\label{eq-u}$$"+"\n<!-- [EQ] eq-other -->"]:
            data["cells"].append(cell("bad",source))
            with self.assertRaises(PublicationError): render()
            data["cells"].pop()

    def test_proposed_tree_does_not_ignore_masked_hints(self):
        report=document(self.raw,"outline",dict(quarto=Q),name="Reading",show_queries=False)
        row=report["review"]["groups"][0]["cells"][0]
        self.assertFalse(row["hint"] or row["headings"])


    def test_numeric_uid_cache_for_version_probe(self):
        from wb_scientific_publishing.notebook import cli
        original=cli.command
        seen=[]
        def checked(command,**options):
            directory=Path(options["cwd"])
            self.assertTrue(directory.is_dir())
            seen.append(directory)
            return original(command,**options)
        with patch.object(cli,"command",side_effect=checked):
            self.assertIn("content",document(self.raw,"html",dict(quarto=Q),name="Reading"))
        self.assertEqual(len(seen),3)
        self.assertTrue(all(not path.exists() for path in seen))

