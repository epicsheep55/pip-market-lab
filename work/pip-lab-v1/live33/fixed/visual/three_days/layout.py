"""Read one static file under an isolated offline Chrome profile. Write only sibling receipts."""
from base64 import b64decode
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import json
import time

HERE=Path(__file__).resolve().parent
PAGE=HERE/"ThreeDays.html"
Browser=run_path(str(HERE.parents[3]/"relay128/visual/screen.py"))["LocalBrowser"]
WIDTHS=[320,340,360,365,366,375,390,412,428,530,531,600,740,768,790,791,820,930,931,1024,1152,1280,1440,1920]
digest=lambda b:sha256(b).hexdigest()
CHECK="""(()=>{
 const all=s=>Array.from(document.querySelectorAll(s)),r=e=>e.getBoundingClientRect(),bad=[];
 for(const e of all('body *')){
   const a=r(e),s=getComputedStyle(e);
   if(!a.width||!a.height||a.left<-.55||a.right>innerWidth+.55||s.display==='none'||s.visibility!=='visible'||s.opacity==='0'
      ||(s.display!=='inline'&&e.clientWidth&&e.scrollWidth>e.clientWidth+1)
      ||(s.display!=='inline'&&e.clientHeight&&e.scrollHeight>e.clientHeight+1&&s.overflowY!=='visible')
      ||parseFloat(s.fontSize)<13)bad.push([e.tagName,e.id||e.className,a.x,a.right,e.scrollWidth-e.clientWidth]);
 }
 for(const group of ['header>*','.summary>div','.split-labels>span','.explain>section','.tables>section','table tr','td','footer span']){
   const coords=all(group).map(r);
   for(let i=0;i<coords.length;i++)for(let j=0;j<i;j++){
     const a=coords[i],b=coords[j];
     if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+.6&&Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+.6)
        bad.push(['overlap',group,i,j]);
   }
 }
 const [stake,profit]=all('.split i').map(e=>r(e).width);
 return {bad,width:innerWidth,page:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,
    cols:new Set(all('.tables>section').map(e=>Math.round(r(e).left))).size,
    kpi:new Set(all('.summary strong').map(e=>Math.round(r(e).top))).size,
    labels:Object.fromEntries(all('td[id],strong[id],b[id]').map(e=>[e.id,e.innerText])),
    ratio:stake/(stake+profit),status:document.querySelector('.status').innerText,
    focusable:all('a,input,button,[tabindex],select').length,offline:navigator.onLine===false};
})()"""


def run():
    expected=run_path(str(HERE/"precision/verify.py"))["expected"]()
    raw=PAGE.read_bytes()
    assert b"default-src 'none'" in raw and all(s not in raw for s in [b'<script',b'<iframe',b'href=',b'src=',b'url('])
    log=dict(sha256=digest(raw),images={},layouts=[],accessibility=[])
    with TemporaryDirectory(dir=HERE,prefix="offline-",ignore_cleanup_errors=True) as temp:
        b=Browser(str(Path(temp)/"profile"))
        try:
            target=b.call("Target.createTarget",url="about:blank")["targetId"]
            b.session=b.call("Target.attachToTarget",targetId=target,flatten=True)["sessionId"]
            for mod in ("Network","Runtime","Page","Accessibility"):
                b.call(mod+".enable")
            b.call("Network.emulateNetworkConditions",offline=True,latency=0,downloadThroughput=0,uploadThroughput=0)
            b.call("Emulation.setScriptExecutionDisabled",value=True)
            log["browser"]=b.call("Browser.getVersion")["product"]
            b.call("Page.navigate",url=PAGE.as_uri())
            for _ in range(120):
                if b.evaluate("document.readyState==='complete'&&!!document.querySelector('#best')"):
                    break
                time.sleep(.03)
            for w in WIDTHS:
                b.call("Emulation.setDeviceMetricsOverride",width=w,height=844 if w<=790 else 955,deviceScaleFactor=1,mobile=w<=790)
                b.call("Page.getLayoutMetrics")
                row=b.evaluate(CHECK)
                assert not row["bad"] and row["width"]==row["page"]==w,(w,row["bad"])
                assert row["cols"]==(1 if w<=790 else 2) and row["labels"]==expected,(w,row["labels"])
                assert row["offline"] and not row["focusable"] and row["status"]=="Rule rejected"
                assert abs(row["ratio"]-.6180862688/1.2395727864)<.0001,row["ratio"]
                log["layouts"].append(row)
                if w in (390,1280):
                    name="Phone.png" if w==390 else "Desktop.png"
                    png=b64decode(b.call("Page.captureScreenshot",format="png",captureBeyondViewport=True,
                               clip=dict(x=0,y=0,width=w,height=row["height"],scale=1))["data"])
                    (HERE/name).write_bytes(png)
                    log["images"][name]=dict(width=w,height=row["height"],sha256=digest(png))
                    nodes=b.call("Accessibility.getFullAXTree")["nodes"]
                    count=Counter(n["role"]["value"] for n in nodes)
                    roles={k:count[k] for k in ("table","columnheader","rowheader","cell","link","button")}
                    assert roles==dict(table=2,columnheader=8,rowheader=8,cell=24,link=0,button=0),roles
                    titles=[n["name"]["value"] for n in nodes if n["role"]["value"]=="table"]
                    assert all(titles) and len(set(titles))==2
                    log["accessibility"].append(dict(width=w,roles=roles,titles=titles))
            urls={r["request"]["url"] for r in b.events["Network.requestWillBeSent"]}
            assert urls=={PAGE.as_uri()} and not b.events["Runtime.exceptionThrown"] and raw==PAGE.read_bytes()
            log.update(other_requests=0,exceptions=0)
        finally:
            b.close()
    (HERE/"Layout.json").write_text(json.dumps(log,indent=1)+"\n",encoding="utf8")
    print("PASS",len(WIDTHS),"widths, two labeled tables, 35 printed amounts and counts, local file only")
    print([(r["width"],r["kpi"]) for r in log["layouts"] if r["kpi"]!=(2 if r["width"]<=790 else 1)])
    print(log["sha256"])


if __name__=="__main__":
    run()
