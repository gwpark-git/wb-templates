"""Build the reading indexes from the resolved document, separately from evidence."""
from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
import re
from .plan import anchor, text
from .extract import need
from .editorial import short, suggestion


def link(key, label, cls=""):
    return '<a class="'+cls+'" href="#'+key+'">'+escape(label)+'</a>'


def menu(key,title,items,opened=False):
    return '<details id="'+key+'"'+(' open' if opened else '')+'><summary>'+title+'</summary>'+(
        "".join(items) or '<p class="empty">None in this reading</p>')+'</details>'


def plain(value):
    """Render a very short jump label. The source equation remains unchanged."""
    s=value
    s=re.sub(r"\\(?:left|right|displaystyle|bigg?|Bigg?|quad)\b", "", s)
    for tex,mark in {"eta":"η","zeta":"ζ","rho":"ρ","pi":"π","nabla":"∇","mu":"μ","alpha":"α","tau":"τ",
                     "Delta":"Δ","gamma":"γ","theta":"θ","sigma":"σ","beta":"β","phi":"ϕ","omega":"ω",
                     "infty":"∞","partial":"∂","ell":"ℓ","langle":"⟨","rangle":"⟩","cdot":"·"}.items():
        s=re.sub(r"\\"+tex+r"\b",mark,s)
    s=re.sub(r"\\(?:mathrm|mathbf|bm|mathsf|mathcal|text|operatorname|boxed)\b","",s)
    s=re.sub(r"[\${}\\]","",s)
    return short(s.strip(" .:·"),68)


class Indexes:
    def __init__(self, inv, resolved, visible, public, labels=None):
        self.items,self.equations,self.requests=[],[],[]
        self.displays=[]
        self.labels=labels or {}
        self.used=set()
        self.figures,self.math,self.key_count=0,0,0
        self.names=Counter()
        self.by_section=defaultdict(list)
        self.titles={s["id"]:s["title"] for s,_ in resolved}
        self.destinations=defaultdict(list)
        self.questions={}
        seen=set()
        for section,parts in resolved:
            for piece,c,blocks in parts:
                cid=c["id"]
                key=anchor(cid) if cid not in seen else anchor(cid)+"-"+blocks[0]["id"]
                seen.add(cid)
                if visible["queries"] and not public and c["query"]!="none":
                    self.questions[cid]=c
                sources=set([piece["query"]] if piece.get("query") else [])
                for idx in c["answers"]:
                    event=inv["history"][idx-1]
                    if event["target_state"]=="current":
                        sources.add(event["target"])
                for source in sources:
                    self.destinations[source].append((key,c["number"],section["title"]))
        for cid,c in sorted(self.questions.items(),key=lambda x:x[1]["number"]):
            evidence={"recorded":"Recorded","candidate":"Possible","editorial":"Editorial","marked":"Marked"}[c["query"]]
            caption=self.name(anchor(cid),suggestion(c))
            self.requests.append(link(anchor(cid),str(c["number"])+" · "+caption,"request")+
                                 '<span class="flag">'+evidence+'</span>')
            for key,number,title in self.destinations[cid]:
                self.requests.append(link(key,"↳ "+str(number)+" · "+short(title,58),"reply"))

    def name(self,key,default):
        if key in self.labels:
            self.used.add(key)
            return self.labels[key]
        return short(default,86)

    def label(self,key,caption):
        self.items.append(link(key,caption,"object"))
        return '<div class="object-label" id="'+key+'">'+escape(caption)+'</div>'

    def figure(self,title):
        self.figures+=1
        key="fig-"+str(self.figures)
        caption="Figure "+str(self.figures)+" · "+self.name(key,title)
        self.items.append(link(key,caption,"object"))
        return key,caption

    def math_links(self,item,section,heading,formulas):
        chunks=[]
        rows=iter(item.get("displays",[]))
        for i,(formula,is_display) in enumerate(formulas,1):
            self.math+=1
            row=next(rows) if is_display else None
            if row:
                self.displays.append(dict(row,math=self.math,section=section["id"],block=item["id"]))
                chunks.append('<span class="display-anchor" id="'+row["id"]+'"></span>')
            if not (re.search(r"\\boxed\s*\{",formula) or (row and (row["name"] or row["id"] in self.labels))):
                continue
            self.key_count+=1
            legacy="eq-"+item["id"]+"-"+str(i)
            key=row["id"] if row else legacy
            base=(row or {}).get("name") or plain(heading) or section["title"]
            short_name=self.name(key if key in self.labels else legacy,base)
            self.names[short_name]+=1
            if self.names[short_name]>1:
                short_name+=" · "+str(self.names[short_name])
            caption=str(self.key_count)+" · "+short_name
            self.by_section[section["id"]].append(link(key,caption,"key-equation"))
            self.equations.append(dict(id=key,number=self.key_count,math=self.math,name=short_name,section=section["id"]))
            attr='' if row else ' id="'+key+'"'
            chunks.append('<span class="equation-anchor"'+attr+'><span>'+escape(caption)+'</span></span>')
        return "".join(chunks)

    def render(self,toc):
        need(set(self.labels)==self.used,"stale_label","A name no longer matches an object in this reading.")
        groups=[menu("equations-"+sid,escape(self.titles[sid]),items) for sid,items in self.by_section.items()]
        return (menu("chapters","Contents",toc,True)+menu("requests","User Requests",self.requests)+
                menu("objects","Figures &amp; Tables",self.items)+menu("equations","Key Equations",groups))


def normalize_enclosures(content):
    """Avoid both native menclose and a second CSS frame. Keep the TeX annotation."""
    stack=[]
    def change(m):
        tag=m[0]
        if tag.startswith("</"):
            need(stack,"math_box","Unbalanced MathML enclosure.")
            return "</mrow>" if stack.pop() else tag
        box=bool(re.fullmatch(r'<menclose\s+notation="box"\s*>',tag))
        parent=any(stack)
        stack.append(box)
        if box:
            return '<mrow>' if parent else '<mrow data-wb-box="1">'
        return tag
    result=re.sub(r"</?menclose\b[^>]*>",change,content)
    need(not stack,"math_box","Unbalanced MathML enclosure.")
    return result
