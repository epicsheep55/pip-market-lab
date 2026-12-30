"""Render the isolated Checks fragment only, in a temporary offline browser profile."""
from base64 import b64encode,b64decode
from hashlib import sha256
import json
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
WEB = LAB / "live33/operator/staged/dashboard/web"
if not (WEB / "app.css").is_file():
    WEB = LAB.parents[1] / "outputs/crypto_consensus/dashboard/web"
STAGED = HERE / "stage/dashboard/web/app.js"

def read(name):
    return (HERE / name).read_text(encoding="utf-8")


def fragment():
    css = (WEB / "app.css").read_text(encoding="utf-8")
    font = b64encode((WEB / "manrope.woff2").read_bytes()).decode()
    css = css.replace("url('/manrope.woff2')", "url(data:font/woff2;base64,"+font+")")
    html=(WEB / "index.html").read_text(encoding="utf-8")
    pos=html.index('<div class="bar"><h2>Evidence coverage</h2>')
    card=html[pos:html.index('<div id="evidenceChecks"></div>',pos)]+'<div id="evidenceChecks"></div>'
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'">
<style>"""+css+"""
body{width:100%;max-width:535px;padding:12px;margin:0 auto}
.checks{min-width:0;display:block}
#fixture{margin:0 0 8px;color:var(--muted);font-size:12px}
</style><body><p id="fixture">Isolated display test · synthetic candidates</p><div class="checks">
<section class="card">"""+card+"""</section></div><div id="testModal" hidden></div><span id="amount" hidden></span></body></html>"""


def harness():
    src = STAGED.read_text(encoding="utf-8")
    def part(a,b):
        return src[src.index(a):src.index(b,src.index(a)+len(a))]
    def line(a):
        return src[src.index(a):src.index("\n",src.index(a))]
    def func(name):
        start=src.index("function "+name+"(")
        return src[start:src.index("\n}",start)+2]
    js = [
        "'use strict';",
        line('const $ = '), line("const esc="), line("const num="),
        "let testNow=1800000000;Date.now=()=>testNow*1000;",
        "let statusData,current,screened; const connected=()=>current;",
        part("const labels={","const purpose={"),
        line("const book="),line("const fixed="),part("const priorBudget=","const noPause="),
        line("const scans="),line("const fresh="),func("currentScan"),
        "const icon=()=>'<svg width=\"14\" height=\"14\" aria-hidden=\"true\"></svg>',scanRow=()=>'',sniperDetails=()=>[],selectionGuide=()=>'';",
        "const modal=(title,html)=>{$('testModal').innerHTML=html};",
        part("const inputs=[","const textValue="),line("const textValue="),line("const sourceLine="),
        line("const stateTone="),part("function evidenceState(","function telegramConnections("),
        line("function grid("),func("openSource"),func("blockerText"),func("quorumBlocker"),
        """function drawCase(f){
          testNow=f.now||1800000000;
          statusData=f.public||{...f.status,paper:false,roster:strengthRoster,portfolio:{risk_mode:'fixed'},limits:fixed,
            scans:f.rows.map(r=>({...r,source:'live',roster:strengthRoster}))};
          current=f.current&&currentScan();screened=inputRows();
          if(screened.length!==(f.filtered?0:statusData.scans.length))throw Error('Filter disagreement '+f.id);
          if(f.public&&f.public.scans.some(r=>'quote_at' in r||'exit_quote_at' in r))throw Error('Private time leaked');
        """,
        "const cast=statusData.voters||0,feeds=statusData.sources||{};",
        "const sourceSummary=()=>({items:[sourceReview(inputsFor().at(-1),screened)],label:'Fixture'});",
        part("  const summary=sourceSummary();\n  const screened=inputRows(),quotes=", "  const signal=(statusData.run_id").replace("const screened=inputRows(),quotes=", "const quotes="),
        """$('coverageCaption').textContent='Entry/exit excerpt from the Checks screen.';
          const button=document.querySelector('[data-evidence="quote"]');
          const note=$('quoteMonitor').textContent,label=button.querySelector('.pill').textContent;
          const data=quoteReviewInfo(statusData,screened,current);
          if(f.filtered&&(data.label!=='Unverified'||data.count||/expiry still ahead/.test(note)))throw Error('Filtered candidate misreported '+f.id);
          if(f.public&&!f.filtered&&data.count!==statusData.quote_monitor.complete)throw Error('Published counts '+f.id);
          if(!note.includes(data.note)||label!==data.label||button.querySelector('.pill.green'))throw Error('Stale notice '+f.id);
          if(!note.includes('do not authorize a trade'))throw Error('Missing disclaimer');
          const b=button.getBoundingClientRect();
          if(b.width<44||b.height<44||document.documentElement.scrollWidth>window.innerWidth+1)throw Error('Layout '+f.id);
          for(const e of [button,$('quoteMonitor'),...document.querySelectorAll('dt,dd,.pill,.sourceCount')]){
            const r=e.getBoundingClientRect();
            if(r.left<0||r.right>window.innerWidth+1||e.scrollWidth>e.clientWidth+2)throw Error('Clip '+f.id+' '+e.innerText);
          }
          openSource('quote');
          if(document.querySelector('.evidenceTotals').getBoundingClientRect().height>=100)throw Error('Misapplied waiting panel '+f.id);
          if(!$('testModal').textContent.includes(data.note.replace(/Latest pair (?:expiry still ahead|expires now)[.]/,'Reopen to recheck expiry.')))throw Error('Panel and detail disagree '+f.id);
          return {label,note,coverage:button.querySelector('.sourceCount').textContent,detail:data.detail};
        }
        function bot(raw){
          return quorumBlocker({vetoes:['MACRO_CHIEF'],votes:[{agent:'MACRO_CHIEF',reason:raw,vote:'NO'},{agent:'WHALE_TRACKER',reason:'',vote:'YES'}]});
        }""",
    ]
    code="\n".join(js)
    if any(word in code for word in ("fetch(", "WebSocket(", "getJSON(", "setInterval(", "localStorage")):
        raise ValueError("Non-display dependency in isolated harness")
    return code


def run():
    helper=run_path(str(LAB/"relay128/visual/screen.py"))
    profile = helper["LocalBrowser"]
    cases = json.loads(read("precision/Fixtures.json"))
    for variant in json.loads(read("precision/Variants.json")):
        sample = next(f for f in cases if f["id"]==variant["base"])
        rows=[{**sample["rows"][0],**variant["row"]}]
        status=sample["status"]|({"risk_outage":variant["risk"]} if "risk" in variant else {})
        cases.append(dict(id=variant["id"],rows=rows,status=status,current=True))
    views={}
    actual=run_path(str(HERE/"precision/producer.py"))["build"](views.__setitem__)
    if actual!=json.loads(read("precision/Projection.json")):
        raise ValueError("Producer no longer matches")
    for item in actual:
        name=item["id"]
        cases.append({"id":"public_"+name,"public":views[name],"current":item["current"],"now":item["now"]})
    checked=views["checked_buy_first"]
    for label,delta in (("before",-1),("at",0),("after",1)):
        cases.append({"id":"boundary_"+label,"public":checked,"current":True,"now":checked["quote_monitor"]["fresh_until"]+delta})
    for field,bad in (("source","mock"),("roster","wrong"),("legacy_roles",True),("risk_unverified",True)):
        blocked=deepcopy(checked)
        target=blocked["portfolio"] if field=="risk_unverified" else blocked["scans"][0]
        target[field]=bad
        cases.append({"id":"filter_"+field,"public":blocked,"current":True,"filtered":True})
    with TemporaryDirectory(prefix="probe-",dir=HERE,ignore_cleanup_errors=True) as root:
        page=Path(root)/"checks.html"
        page.write_text(fragment(),encoding="utf-8")
        profile.navigate.__globals__["PAGE"]=page
        browser=profile(str(Path(root)/"profile"))
        try:
            version=browser.call("Browser.getVersion")["product"]
            browser.navigate()
            browser.evaluate(harness())
            browser.evaluate("const batch="+json.dumps(cases)+";document.fonts.ready.then(()=>true)")
            wording=browser.evaluate("""[
                bot('Quote deferred · required Sniper chart check failed'),
                bot('Quote deferred · at least three independent checks cannot pass'),
                bot('Quote deferred · details unavailable')]""")
            if not ("chart" in wording[0] and "three" not in wording[0] and "three" in wording[1] and "three" not in wording[2]):
                raise AssertionError("Deferral text")
            widths=[320,375,390,768,1280]
            outputs=None
            for width in widths:
                browser.viewport(width,865,width<768)
                rendered=browser.evaluate("Object.fromEntries(batch.map(f=>[f.id,drawCase(f)]))")
                if outputs is not None and rendered!=outputs:
                    raise AssertionError("Width changed wording")
                outputs=rendered
                if width in (390,1280):
                    browser.evaluate("drawCase(batch["+("0" if width==390 else "1")+"])")
                    size=browser.evaluate("({w:document.body.getBoundingClientRect().width,h:document.querySelector('.card').getBoundingClientRect().bottom+12})")
                    img=browser.call("Page.captureScreenshot",format="png",clip=dict(x=(width-size['w'])/2,y=0,width=size['w'],height=size['h'],scale=1))
                    (HERE/("Phone.png" if width==390 else "Checks.png")).write_bytes(b64decode(img["data"]))
            seen=browser.events["Network.requestWillBeSent"]
            if any(x["request"]["url"]!=page.as_uri() and not x["request"]["url"].startswith("data:font/") for x in seen):
                raise AssertionError("Unexpected browser load")
            if browser.events["Runtime.exceptionThrown"]:
                raise AssertionError("Unhandled rendering error")
            report=dict(browser=version,offline=True,external_requests=0,states=len(cases)*len(widths),widths=widths,
                        scope="Isolated quote card, counts, services, modal explanation and three deferral messages. Other screens stubbed or omitted.",
                        staged_sha256=sha256(STAGED.read_bytes()).hexdigest(),deferral_text=wording,rendered=outputs)
            (HERE/"Browser.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
            print(version,report["states"],"isolated display states, no external requests")
        finally:
            browser.close()


if __name__ == "__main__":
    run()
