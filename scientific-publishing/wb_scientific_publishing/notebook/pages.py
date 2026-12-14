"""Split a verified, script-limited document. Never render separate input fragments."""
from html import escape
from html.parser import HTMLParser
import re
from .extract import need
from .plan import anchor

NAME=re.compile(r"chapter-[0-9]{3,4}\.html\Z")
# These are controlled Quarto tags. Reader source is quoted or sanitized earlier.
TAG=re.compile(r'<(?:a|span|math|div|h[1-6]|figure|nav|header|details|section|p|button|table|script|li|pre|code|sup|ol|ul|aside|main|label|footer)\b[^<>]*>')
ID=re.compile(r'\bid="([^"]+)"')
HREF=re.compile(r'\bhref="#([^"]+)"')
SCRIPTS=re.compile(r'<script\b[^>]*>.*?</script>',re.S)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
        self.links=[]

    def handle_starttag(self,tag,attrs):
        row=dict(attrs)
        if "id" in row:
            need(row["id"] not in self.ids,"duplicate_anchor","A page has duplicate anchors.")
            self.ids.add(row["id"])
        target=row.get("href","")
        if target and not target.startswith("https://"):
            self.links.append(target)


def check_pages(files):
    reads={}
    for name,value in files.items():
        page=Links()
        page.feed(value)
        page.close()
        reads[name]=page
    count=0
    for name,page in reads.items():
        for ref in page.links:
            target,sep,key=ref.partition("#")
            target=target or name
            need(target in reads and (not sep or key in reads[target].ids),
                 "page_link","Chapter navigation could not be resolved.")
            count+=1
    return count


def chapters(rendered,inv,resolved):
    explicit={q["target"] for q in inv.get("cues",[]) if q["action"]=="page" and q["target"]}
    starts=[]
    remaining=set(explicit)
    for i,(section,parts) in enumerate(resolved):
        first=parts[0][1]["id"]
        page=first in remaining
        remaining.discard(first)
        if not i or page or (not explicit and section["level"]==1):
            key="part-"+section["id"]
            pos=rendered.find('<h'+str(1+section["level"])+' id="'+key+'">')
            need(pos>=0,"page_heading","A chapter heading is missing.")
            starts.append((pos,section["title"],key))
    need(not remaining,"page_boundary","Start a section at each selected Page cue or adjust the plan.")
    need(1<=len(starts)<=200,"page_limit","Choose up to 200 major chapters.")
    first=starts[0][0]
    header=rendered[:first]
    end=rendered.rindex("</body>")
    tail=rendered[end:]
    names=["chapter-%03d.html"%(i+1) for i in range(len(starts))]
    scripts=SCRIPTS.findall(rendered[first:end])
    payloads={ID.search(s.partition(">")[0])[1].removeprefix("panel-measurements"):s
              for s in scripts if s.startswith('<script type="application/json"') or 'class="panel-data"' in s[:180]}
    engine=[s for s in scripts if s not in payloads.values()]
    positions=[v[0] for v in starts]+[end]
    chunks=[SCRIPTS.sub("",rendered[a:b]) for a,b in zip(positions,positions[1:])]
    routes={}
    for name,chunk in zip(names,chunks,strict=True):
        for tag in TAG.finditer(chunk):
            match=ID.search(tag[0])
            if match:
                routes[match[1]]=name
    pages={}
    for i,(name,chunk) in enumerate(zip(names,chunks,strict=True)):
        nav=[]
        for j,word in ((i-1,"← Previous"),(i+1,"Next →")):
            if 0<=j<len(names):
                nav.append('<a href="'+names[j]+'#'+starts[j][2]+'">'+word+' · '+escape(starts[j][1])+'</a>')
        bar='<div class="page-links"><span>Chapter '+str(i+1)+' of '+str(len(names))+'</span>'+"".join(nav)+'</div>'
        active=[s for suffix,s in payloads.items() if 'id="measurement-view'+suffix+'"' in chunk]
        text=header+bar+chunk+bar
        def fix(tag):
            def adjust(link):
                dest=routes.get(link[1])
                return 'href="'+dest+'#'+link[1]+'"' if dest and dest!=name else link[0]
            return HREF.sub(adjust,tag[0])
        body=TAG.sub(fix,text)
        if active:
            body+="\n".join(active+engine)
        pages[name]=body+tail
    check_pages(pages)
    return pages
