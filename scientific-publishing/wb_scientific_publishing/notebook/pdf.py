"""Local printing of a verified reading edition. No supplied script or PDF engine."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile

from .extract import need
from .pages import SCRIPTS

# This code runs only in the short-lived printing copy. Embedded viewer data
# and scripts have already been removed. No user text is interpolated.
FIT = """<script>
for(const d of document.querySelectorAll('details')){
  if(!d.closest('nav') && !d.classList.contains('local-toc')) {
    if(d.querySelector('pre.cell-source')) d.open=true;
  }
}
function fit(){
  for(const node of document.querySelectorAll('table,math[display=block],math[display=inline]')){
    const w=node.parentElement.clientWidth;
    if(!w) continue;
    const px=Math.max(node.scrollWidth,node.getBoundingClientRect().width);
    if(px>w+1){
      node.style.fontSize=(parseFloat(getComputedStyle(node).fontSize)*w/px*.95)+'px';
    }
  }
}
fit();
document.fonts.ready.then(fit);
</script>"""


def print_pdf(html,output,chromium=None):
    """Call only after verification. The page has no file or network dependencies."""
    exe=shutil.which(chromium or "chromium")
    need(exe and Path(exe).is_absolute(),"pdf_browser","Select a local Chromium executable for PDF export.")
    with tempfile.TemporaryDirectory(prefix="wb-verified-print-") as directory:
        root=Path(directory)
        raw=SCRIPTS.sub("",html)
        need("<script" not in raw.casefold(),"pdf_active","Unexpected script in print input.")
        policy=('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                'style-src \'unsafe-inline\'; img-src data:; script-src \'unsafe-inline\'; base-uri \'none\'">')
        # Use the same content width before printing so wide math is measured
        # while the page is laid out. No arbitrary browser argument is accepted.
        raw=raw.replace("<head>","<head>"+policy,1).replace("</head>",
             "<style>body{width:176mm!important;padding:0!important;left:auto!important;max-width:none!important}"
             "table{display:table!important}td,th{min-width:0!important}html{font-size:10.65pt!important}</style></head>",1)
        (root/"print.html").write_text(raw.replace("</body>",FIT+"</body>"),encoding="utf-8")
        env=dict(PATH="/usr/bin:/bin",HOME=directory,LANG="C.UTF-8",TZ="UTC",TMPDIR=directory)
        args=[exe,"--headless","--disable-gpu","--disable-dev-shm-usage","--disable-background-networking",
              "--disable-component-update","--disable-default-apps","--disable-extensions","--no-first-run",
              "--disable-sync","--no-default-browser-check","--host-resolver-rules=MAP * ~NOTFOUND",
              "--no-pdf-header-footer","--no-proxy-server","--user-data-dir="+str(root/"user"),
              "--print-to-pdf="+str(root/"reading.pdf"),(root/"print.html").as_uri()]
        with subprocess.Popen(args,cwd=directory,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,env=env,start_new_session=True) as child:
            try:
                code=child.wait(timeout=150)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid,signal.SIGKILL)
                child.wait()
                code=-1
        path=root/"reading.pdf"
        need(code==0 and path.is_file() and 512<path.stat().st_size<=96*1024**2,
             "pdf_failed","The local browser did not produce a PDF. Check installation and retry or export HTML.")
        content=path.read_bytes()
        pages=len(re.findall(rb"/Type\s*/Page\b",content))
        need(content.startswith(b"%PDF-") and content.rstrip().endswith(b"%%EOF") and pages and
             not re.search(rb"/(?:JavaScript|Launch|EmbeddedFile)\b",content),
             "invalid_pdf","The generated PDF failed its format check.")
        output.write_bytes(content)
        return {"pages":pages,"bytes":len(content),"engine":"Chromium","source":"static reading"}
