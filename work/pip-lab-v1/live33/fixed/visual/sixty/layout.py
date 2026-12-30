"""Render only synthetic, labeled copies. Check navigation beside temporary read-only content."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
from tempfile import TemporaryDirectory
from collections import Counter
from base64 import b64decode
import json

HERE=Path(__file__).resolve().parent
api=run_path(str(HERE.parent/"lab/offline.py"))
Browser=api["api"]["Browser"]
PUB=api["PUB"]
render=run_path(str(HERE/"render.py"))["render"]
examples=run_path(str(HERE/"precision/fixtures.py"))
WIDTHS=[320,360,375,390,400,401,428,480,481,520,521,600,700,701,768,870,871,1024,1280,1440]
LINKS=["Lab.html","NativeTest.html","Roadmap.html"]
digest=lambda b:sha256(b).hexdigest()

probe="""(()=>{
 const rows=s=>Array.from(document.querySelectorAll(s)),bounds=e=>e.getBoundingClientRect();
 const bad=[];
 for(const e of rows("body *")){
   const r=bounds(e),s=getComputedStyle(e);
   if(s.display==='none'&&e.matches('.brand span'))continue;
   if(s.clipPath!=='none'&&e.matches('thead th:first-child'))continue;
   if(!r.width||!r.height||r.left<-.55||r.right>innerWidth+.55||s.display==='none'||s.visibility!=='visible'||s.opacity==='0'
      ||(s.display!=='inline'&&e.clientWidth&&e.scrollWidth>e.clientWidth+1)
      ||(s.display!=='inline'&&e.clientHeight&&e.scrollHeight>e.clientHeight+1&&s.overflowY!=='visible')
      ||parseFloat(s.fontSize)<13)bad.push([e.tagName,e.id||e.className,r.x,r.right,e.scrollWidth-e.clientWidth]);
 }
 for(const group of ['a','header>*','.warning>*','.hero>div','dl>div','tbody td','tbody th','.limits>div','footer span']){
   const coords=rows(group).map(bounds);
   for(let i=0;i<coords.length;i++)for(let j=0;j<i;j++){
     const a=coords[i],b=coords[j];
     if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+.6&&Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+.6)
        bad.push(['overlap',group,i,j]);
   }
 }
 for(const a of rows("nav a")){
   const r=bounds(a);
   if(!a.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)))bad.push("unreachable");
 }
 return {bad,width:innerWidth,page:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,
    rows:rows('tbody tr').map(e=>e.id),cells:rows('tbody td').length,links:rows('nav a').map(e=>e.getAttribute('href')),
    labels:Object.fromEntries(['assigned','verified','availability','partial','repeats','unseen'].map(k=>[k,document.getElementById(k).innerText])),
    banner:document.querySelector('.warning').innerText.includes('Synthetic preview only')};
})()"""


def capture(b,log,name,w,h):
    assert name in {"Phone.png","Desktop.png","ZeroPhone.png","ZeroDesktop.png","InterruptedPhone.png","InterruptedDesktop.png"}
    raw=b64decode(b.call("Page.captureScreenshot",format="png",captureBeyondViewport=True,
                          clip=dict(x=0,y=0,width=w,height=h,scale=1))["data"])
    (HERE/name).write_bytes(raw)
    log.setdefault("images",{})[name]=dict(sha256=digest(raw),width=w,height=h)


def run():
    inputs=examples["cases"]()
    sources={k:render(v).encode("utf8") for k,v in inputs.items()}
    for k,raw in sources.items():
        assert b"<script" not in raw and b"default-src 'none'" in raw
        examples["check"](inputs[k],raw.decode("utf8"))
    (HERE/"Sixty.html").write_bytes(sources["mixed"])
    reports={name:(PUB/name).read_bytes() for name in LINKS}
    assert all(b"default-src 'none'" in blob and b'<script src=' not in blob and b'<iframe' not in blob for blob in reports.values())
    files={**{k+".html":raw for k,raw in sources.items()},**reports}
    log=dict(sources={k:digest(v) for k,v in files.items()},layouts={},navigation=[],semantics=[])
    with TemporaryDirectory(dir=HERE,prefix='preview-',ignore_cleanup_errors=True) as temp:
        test=Path(temp)/"copies"
        test.mkdir()
        for k,raw in files.items():
            (test/k).write_bytes(raw)
        b=Browser(str(Path(temp)/"profile"))
        try:
            target=b.call("Target.createTarget",url="about:blank")["targetId"]
            b.session=b.call("Target.attachToTarget",targetId=target,flatten=True)["sessionId"]
            for mod in ("Network","Runtime","Page","Accessibility"):
                b.call(mod+".enable")
            b.call("Network.emulateNetworkConditions",offline=True,latency=0,downloadThroughput=0,uploadThroughput=0)
            log["browser"]=b.call("Browser.getVersion")["product"]
            for name,rec in inputs.items():
                api["api"]["navigate"](b,test/(name+".html"))
                results=[]
                for w in WIDTHS:
                    b.viewport(w,844 if w<=700 else 955,w<=700)
                    row=b.evaluate(probe)
                    assert row["width"]==row["page"]==w and not row["bad"],(name,w,row["bad"][:5])
                    assert row["rows"]==[f"screen-{i}" for i in range(1,13)] and row["cells"]==36
                    assert row["labels"]==examples["counts"](rec) and row["links"]==LINKS and row["banner"]
                    results.append(row)
                    if w in (390,1280) and name in ("mixed","zero","interrupted"):
                        prefix={"mixed":"","zero":"Zero","interrupted":"Interrupted"}[name]
                        capture(b,log,prefix+("Phone.png" if w==390 else "Desktop.png"),w,row["height"])
                        counts=Counter(n['role']['value'] for n in b.call("Accessibility.getFullAXTree")["nodes"])
                        required=dict(table=1,columnheader=4,rowheader=12,cell=36,link=3)
                        roles={k:counts[k] for k in required}
                        assert roles==required,(name,w,roles)
                        log["semantics"].append(dict(case=name,width=w,roles=roles))
                log["layouts"][name]=results
            for w in (390,1280):
                b.viewport(w,844 if w==390 else 955,w==390)
                for i,name in enumerate(LINKS,1):
                    api["api"]["navigate"](b,test/"mixed.html")
                    for _ in range(i):
                        b.key("Tab",9)
                    assert b.evaluate("document.activeElement.getAttribute('href')")==name
                    assert b.evaluate("document.activeElement.matches(':focus-visible')&&getComputedStyle(document.activeElement).outlineStyle==='solid'")
                    b.key("Enter",13)
                    api["api"]["ready"](b,name)
                    assert b.evaluate("location.href")==(test/name).as_uri()
                    log["navigation"].append(dict(width=w,tabs=i,name=name))
            urls={r["request"]["url"] for r in b.events["Network.requestWillBeSent"]}
            assert urls <= {(test/k).as_uri() for k in files} and not b.events["Runtime.exceptionThrown"]
            log.update(external_requests=0,exceptions=0)
            (HERE/"Layout.json").write_text(json.dumps(log,indent=1)+"\n",encoding="utf8")
            print("PASS",len(inputs),"synthetic cases at",len(WIDTHS),"widths, 6 keyboard paths and 6 captures")
        finally:
            b.close()


if __name__=="__main__":
    run()
