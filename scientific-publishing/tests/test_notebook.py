"""Notebook contracts. Fixtures are synthetic, local and never executed as notebooks."""
from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_publishing import png
from wb_scientific_publishing import Scope, PublicationError
from wb_scientific_publishing.policy import digest,canonical
from wb_scientific_publishing.notebook import automatic,extract,resolve
from wb_scientific_publishing.notebook.extract import VIEW, STATE, outline, decode
from wb_scientific_publishing.notebook.panels import validate_panel
from wb_scientific_publishing.notebook.reader import verify, release_guard

Q=os.environ.get("WB_TEST_QUARTO")
EX=Path(__file__).resolve().parents[1]/"examples/notebook"


def cell(key, source, kind="markdown", outputs=()):
    row=dict(id=key,cell_type=kind,source=source,metadata={})
    if kind=="code":
        row.update(outputs=list(outputs),execution_count=None)
    return row


def read(path):
    return json.loads(path.read_bytes())


@unittest.skipUnless(Q,"Set WB_TEST_QUARTO for real parsing and rendering.")
class NotebookEdition(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.work=Path(d.name)
        self.data=self.work/"inputs"
        self.data.mkdir()
        self.scope=Scope([self.data])
        self.book=self.data/"saved.ipynb"
        self.records=self.data/"events.json"

    def record(self,rows,meta=None):
        self.book.write_text(json.dumps(dict(nbformat=4,nbformat_minor=5,cells=rows,metadata=meta or {})))
        return extract(self.scope,self.book,Q)

    def cli(self,stage,*args,target="edition",ok=True,source=None):
        dest=self.work/target
        if stage=="check":
            base=["--edition",str(dest)]
        else:
            base=["--root",str(self.data),"--root",str(EX),"--source",str(source or self.book),"--output",str(dest)]
        child=subprocess.run([sys.executable,"-B","-m","wb_scientific_publishing","--quarto",Q,
                              "notebook",stage,*base,*map(str,args)],cwd=self.work,capture_output=True,text=True)
        self.assertEqual(child.returncode,0 if ok else 2,child.stderr[-1200:])
        return json.loads(child.stdout if ok else child.stderr)

    def error(self,code,fn,*args):
        with self.assertRaises(PublicationError) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code,code,str(caught.exception))

    def test_comment_and_heading_evidence(self):
        rows=[cell("a",'s = """\\n# Request: inside a string\\n"""\\n# ordinary\\nx = 2 # Request: inline'.replace("\\n","\n"),"code"),
              cell("b","#JD: an annotation","code"),cell("c","# Request: a question","code"),
              cell("d","~~~markdown\n# JD Query\n<!-- # Request: quoted -->\n~~~"),cell("e","## JD\n\nNotes"),
              cell("f","## JD Query · Why?"),cell("g","> Request 2: explain"),
              cell("h","<!-- # Request: explain -->"),cell("i","#### Just a heading","code")]
        inv=self.record(rows)
        self.assertEqual([x["query"] for x in inv["cells"].values()],
                         ["none","candidate","marked","none","candidate","marked","candidate","marked","none"])
        self.assertNotIn("recorded",str(outline(inv)))
        self.assertEqual(automatic(inv,"query")["sections"][-1]["id"],"unmapped")

    def test_verified_request_needs_unique_matching_result(self):
        model=read(EX/"series.ipynb")
        packet=read(EX/"events.json")
        self.book.write_bytes((EX/"series.ipynb").read_bytes())
        def annotated():
            packet["notebook"]=digest(self.book.read_bytes())
            self.records.write_text(json.dumps(packet))
            return extract(self.scope,self.book,Q,self.records)
        inv=annotated()
        self.assertEqual(inv["history"][0]["match"],"exact-source")
        self.assertEqual(inv["cells"]["explain"]["answers"],[1])
        model["cells"].append(dict(model["cells"][2],id="second"))
        self.book.write_text(json.dumps(model))
        self.assertEqual(annotated()["history"][0]["match"],"ambiguous")
        model["cells"][1]["source"]+="\n# changed"
        model["cells"].pop()
        self.book.write_text(json.dumps(model))
        self.assertEqual(annotated()["history"][0]["target_state"],"different-revision")
        self.assertNotEqual(annotated()["cells"]["ask"]["query"],"recorded")
        del model["cells"][1]
        self.book.write_text(json.dumps(model))
        self.assertEqual(annotated()["history"][0]["target_state"],"absent")
        packet["events"][0]["request"]["base_sha256"]="0"*64
        self.error("invalid_request",annotated)

    def test_record_replay_interruption_and_replacement(self):
        model=read(EX/"series.ipynb")
        packet=read(EX/"events.json")
        previous=packet["events"][0]
        model["cells"][2]["source"]="A documented replacement."
        self.record(model["cells"])
        packet["notebook"]=digest(self.book.read_bytes())
        rev=dict(operation=previous["operation"],cell="explain",
                 path=[previous["result"]["sha256"],digest(model["cells"][2]["source"])],evidence=["receipt"])
        packet["revisions"].append(rev)
        def run():
            self.records.write_text(json.dumps(packet))
            return extract(self.scope,self.book,Q,self.records)
        self.assertEqual(run()["history"][0]["match"],"documented-revision")
        path=rev["path"]
        rev["path"]=["0"*64,path[-1]]
        self.error("revision",run)
        rev["path"]=path
        packet["events"].append(copy.deepcopy(previous))
        self.error("duplicate_or_invalid_event",run)
        packet["events"][-1].update(turn="t2",operation="second",state="interrupted")
        packet["events"][-1]["request"]["edit_id"]="second"
        self.error("invalid_result",run)
        packet["events"][-1]["result"]=None
        self.assertEqual(run()["history"][1]["match"],"no-result")
        packet["notebook"]="0"*64
        self.error("wrong_edition",run)

    def test_split_reorder_delta_and_regeneration(self):
        first=self.record([cell("a","# One\n\n$y=x$\n\n## Two\n\nMore."),cell("b","Unrelated.")])
        a=first["cells"]["a"]["blocks"]
        p=automatic(first)
        p.update(mode="semantic",sections=[
            dict(id="method",title="Compare",level=1,pieces=[dict(cell="a",**{"from":a[2]["id"]})]),
            dict(id="context",title="Compare",level=2,pieces=[dict(cell="b"),dict(cell="a",through=a[1]["id"])])])
        self.assertEqual(resolve(first,p)[0][1][0][2][0]["title"],"Two")
        bad=copy.deepcopy(p)
        bad["sections"][1]["pieces"][1].pop("through")
        self.error("overlap",resolve,first,bad)
        self.error("section",resolve,first,dict(p,sections=p["sections"][::-1]))
        self.error("original_order",resolve,first,dict(p,mode="original"))
        self.error("incomplete",resolve,first,dict(p,sections=p["sections"][:1]))
        self.error("stale_plan",resolve,first,dict(p,records="0"*64))
        changed=self.record([cell("b","Edited"),cell("a","# One\n\n$y=x$\n\n## Two\n\nMore."),cell("new","New.")])
        delta=outline(changed,first)["changes"]
        self.assertEqual((delta["added"],delta["modified"],delta["moved"]),(["new"],["b"],["b","a"]))
        self.assertEqual(a,changed["cells"]["a"]["blocks"])
        self.error("stale_plan",resolve,changed,p)
        self.error("invalid_cell_id",self.record,[cell("a","One"),cell("a","Two")])
        self.error("duplicate_key",decode,b'{"a":1,"a":2}')

    def test_output_mime_and_widget_with_no_automatic_state_export(self):
        sample=base64.b64encode(png()).decode()
        rich=[dict(output_type="display_data",data={"image/png":sample,"text/html":"<script>unknown()</script>"}),
              dict(output_type="display_data",data={VIEW:{"model_id":"x"},"text/plain":"View fallback"}),
              dict(output_type="display_data",data={VIEW:{"model_id":"absent"}}),
              dict(output_type="error",ename="Example",traceback=["withheld-trace"])]
        inv=self.record([cell("v","raise RuntimeError('never')","code",rich)],
                         {"widgets":{STATE:{"state":{"x":{"model_name":"secret-model-for-test"}}}}})
        v=inv["cells"]["v"]["outputs"]
        self.assertEqual((v[1]["view_state"],v[2]["view_state"]),("model-present","view-only"))
        self.cli("extract")
        self.assertFalse((self.work/"edition/widget-state.private.json").exists())
        self.cli("extract","--save-widget-state",target="private")
        self.assertIn("secret-model-for-test",(self.work/"private/widget-state.private.json").read_text())
        self.cli("build",target="result")
        page=(self.work/"result/note.html").read_text()
        self.assertIn("View fallback",page)
        self.assertIn("data:image/png;base64,",page)
        for marker in ("withheld-trace","secret-model-for-test","unknown()"):
            self.assertNotIn(marker,page)
        rich[0]["data"]["image/png"]="not base64"
        self.error("invalid_image",self.record,[cell("v","x","code",rich)])

    def test_structural_markup_and_original_integrity(self):
        sentinel=self.work/"should-never-exist"
        md=("## Heading\n\nSee [scope](#target).\n\n~~~python\n# A comment, not a heading\n~~~\n\n"
            "### Scope {#target}\n\n$$x^2 + y^2 = z^2$$\n\n<script>inert()</script>\n\n"
            "| A | B |\n|---|---|\n| 2 | 4 |\n\n![remote](https://example.invalid/image.png)")
        inv=self.record([cell("a",md),cell("b",f"open({str(sentinel)!r},'w')","code")])
        before=self.book.read_bytes()
        result=self.cli("build")
        proof=result["verification"]
        self.assertEqual((proof["scripts"],proof["tables"],proof["math"],proof["source_headings"]),(0,1,1,2))
        html=(self.work/"edition/note.html").read_text()
        self.assertIn('href="#'+inv["cells"]["a"]["blocks"][3]["id"]+'"',html)
        self.assertNotIn("<script>inert()",html)
        self.assertNotIn("https://example.invalid",html)
        self.assertFalse(sentinel.exists())
        self.assertEqual(before,self.book.read_bytes())
        self.cli("check","--digest",result["manifest"])
        path=self.work/"edition/note.qmd"
        path.write_text("manual edit")
        self.assertEqual(self.cli("check",ok=False)["code"],"changed_member")
        self.assertEqual(self.cli("build",ok=False)["code"],"output_exists")
        self.assertEqual(path.read_text(),"manual edit")
        self.cli("build",target="new")
        self.assertEqual(html,(self.work/"new/note.html").read_text())

    def test_legacy_question_is_editorial_only_and_tex_is_structural(self):
        inv=self.record([cell("q","# Why is this growing?","code"),
                         cell("a","Use \\(u\\) in the expression.\n\n\\[u(t)=2t\\]\n\n> ## A quoted heading")])
        p=automatic(inv)
        p.update(mode="custom")
        pieces=p["sections"][0]["pieces"]
        pieces[0].update(role="question")
        pieces[1].update(query="q")
        self.error("question_basis",resolve,inv,p)
        pieces[0]["basis"]="Reading order inferred from the lab notes."
        plan=self.data/"plan.json"
        plan.write_text(json.dumps(p))
        result=self.cli("build","--plan",plan)
        self.assertEqual(result["verification"]["math"],2)
        html=(self.work/"edition/note.html").read_text()
        self.assertIn("Editorial question",html)
        self.assertIn("Editorial link",html)
        self.assertNotIn("Recorded request",html)
        self.assertEqual(inv["cells"]["q"]["query"],"none")
        self.assertIn("A quoted heading",html)
        license=EX.parents[1]/"LICENSE"
        self.assertEqual(license.read_bytes(),(EX.parents[1]/"wb_scientific_publishing/templates/notebook-license.txt").read_bytes())

    def test_partial_request_and_visibility_do_not_expose_unselected_text(self):
        inv=self.record([cell("q","## JD Query\n\nSafe portion.\n\n~~~python\nomitted_example()\n~~~\n\nOther private paragraph.")])
        a=inv["cells"]["q"]["blocks"]
        p=automatic(inv)
        p.update(mode="custom",coverage="selection")
        p["sections"][0]["pieces"][0]["through"]=a[1]["id"]
        plan=self.data/"selection.json"
        plan.write_text(json.dumps(p))
        self.cli("build","--plan",plan,"--view","interactive")
        page=(self.work/"edition/note.html").read_text()
        self.assertIn("Safe portion",page)
        self.assertIn("Static fallback",page)
        for marker in ("omitted_example", "Other private paragraph"):
            self.assertNotIn(marker,page)
        self.cli("build","--hide-code",target="prose")
        page=(self.work/"prose/note.html").read_text()
        self.assertIn("Other private paragraph",page)
        self.assertNotIn("omitted_example",page)
        self.cli("build","--hide-queries",target="noquestion")
        self.assertNotIn("Safe portion",(self.work/"noquestion/note.html").read_text())
        (self.work/"edition/extra").write_text("unexpected sibling")
        self.assertEqual(self.cli("check",ok=False)["code"],"unexpected_member")

    def test_duplicate_fragments_keep_local_context(self):
        inv=self.record([cell("a","## Here\n\nSee [this one](#here)."),
                         cell("b","## Here\n\nSee [this one](#here).")])
        self.cli("build")
        page=(self.work/"edition/note.html").read_text()
        for row in inv["cells"].values():
            self.assertGreaterEqual(page.count('href="#'+row["blocks"][0]["id"]+'"'),2)

    def test_scope_and_failed_build_leave_no_edition(self):
        self.record([cell("code","{{< include forbidden.md >}}","code")])
        self.assertEqual(self.cli("build",ok=False)["code"],"source_shortcode")
        self.assertFalse((self.work/"edition").exists())
        link=self.data/"redirect.ipynb"
        link.symlink_to(self.book)
        self.assertEqual(self.cli("build",source=link,ok=False)["code"],"symlink_path")
        self.assertEqual(self.cli("extract",target="inputs/unsafe",ok=False)["code"],"output_overlap")
        self.assertEqual(self.cli("extract","--exclude-root",self.data,ok=False)["code"],"excluded_path")
        self.record([cell("ok","Recovered")])
        self.cli("build")
        self.assertIn("Recovered",(self.work/"edition/note.html").read_text())

    def test_private_and_public_are_separate(self):
        path=EX/"series.ipynb"
        args=["--plan",EX/"public.json","--audience","public","--hide-code","--hide-queries","--hide-outputs"]
        self.assertEqual(self.cli("build",*args,ok=False,source=path)["code"],"release")
        self.cli("build",*args,"--release",EX/"review.json",source=path)
        out=self.work/"edition"
        self.assertFalse((out/"selection.json").exists())
        self.assertNotIn("Which interval",(out/"note.html").read_text())
        plan=read(EX/"public.json")
        packet=read(EX/"review.json")
        fields=dict(queries=False,code=False,outputs=False)
        inv=extract(Scope([EX]),path,Q)
        plan["title"]="Changed"
        self.error("release",release_guard,inv,plan,resolve(inv,plan),packet,fields,None,"static")
        plan["title"]="Private token"
        packet["plan"]=digest(canonical(plan))
        self.error("release",release_guard,inv,plan,resolve(inv,plan),packet,fields,None,"static")
        self.error("release",release_guard,inv,plan,resolve(inv,plan),packet,fields,None,"interactive")

    def test_panel_binding_shape_and_multiple_independent_cells(self):
        path=EX/"series.ipynb"
        inv=extract(Scope([EX]),path,Q)
        board=read(EX/"panel.json")
        validate_panel(board,inv)
        self.error("invalid_panel",validate_panel,dict(board,source_sha256="b"*64),inv)
        bad=copy.deepcopy(board)
        bad["panels"][0]["cases"][0]["x"].pop()
        self.error("invalid_panel",validate_panel,bad,inv)
        self.error("invalid_panel",validate_panel,dict(board,script="unexpected"),inv)
        rows=read(path)["cells"]
        rows.append(dict(rows[3],id="other"))
        self.record(rows)
        extra=self.data/"other.json"
        extra.write_text(json.dumps(dict(board,cell="other",title="Second dataset")))
        reply=self.cli("build","--view","interactive","--panels",EX/"panel.json","--panels",extra)
        self.assertEqual(reply["verification"]["scripts"],3)
        html=(self.work/"edition/note.html").read_text()
        self.assertIn('id="measurement-view-2"',html)
        self.assertIn("Second dataset",html)

    def test_missing_graphic_and_truncated_render_input(self):
        points="1,2 2,3"
        expected=dict(math=[],codes=[],heads=[],tables=0,warnings=[],
                      graphics=[("svg",()),("polyline",(("points",points),))])
        doc='<svg><polyline points="'+points+'"/></svg>'
        verify(doc,expected,None,"static")
        self.error("graphic_changed",verify,doc.replace("1,2 ",""),expected,None,"static")
        self.error("graphic_changed",verify,"<svg></svg>",expected,None,"static")
        from wb_scientific_publishing.notebook import reader
        inv=self.record([cell("q","A simple reading")])
        p=automatic(inv)
        with patch.object(reader,"convert",return_value="truncated"):
            self.error("fragment_changed",reader.assemble,inv,p,resolve(inv,p),"static",
                       dict(code=True,queries=True,outputs=True),("1","2","3",Q),{})

    def test_changed_formula_and_unexpected_script_detected(self):
        expected=dict(math=["x"],codes=[],heads=[],tables=0,warnings=[])
        doc='<math><annotation encoding="application/x-tex">x</annotation></math>'
        verify(doc,expected,None,"static")
        self.error("formula_changed",verify,doc.replace(">x<",">y<"),expected,None,"static")
        self.error("active_content",verify,doc+"<script>ignored</script>",expected,None,"static")

