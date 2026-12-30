"""Read-only audit of the reviewed listener and the three sealed pages, Python 3.12."""
from pathlib import Path
import re
from runpy import run_path

P=run_path(str(Path(__file__).with_name("proof.py")))
VIS,require,digest,token=(P[k] for k in ("VIS","require","digest","token"))
V1="870d4aa62455fb0d0528ce39d5e8e1f1db35986cdf78ecfbc47dd8332b32a124"
V2="f561e5b8898c536ce152ad1f62ca687c798004a862ca9b07ae5bc1062287663a"


def listener(js):
    """Only the reviewed bytes are accepted, including when a new hash would be valid."""
    forbidden=r"\b(fetch|XMLHttpRequest|location|history|hashchange|popstate|URL|navigator|storage|sessionStorage|localStorage|cookie|indexedDB|sendBeacon|postMessage|innerHTML|open|eval|WebSocket|setTimeout|preventDefault)\b"
    require(not re.search(forbidden,js,re.I),"unexpected state, network or navigation")
    require(re.findall(r"\bevent\.(\w+)",js)==["persisted"],"unexpected event field")
    require(js.count(".value")==2 and "const requested = page.valueAsNumber;" in js
            and "page.value = String(Math.min(requested, Number(page.max)));" in js,
            "unexpected control access")
    ordered=[
        "window.cancelAnimationFrame(frame);","frame = null;",
        "window.removeEventListener(type, sync, true);","window.addEventListener('pagehide', cancel);",
        "window.addEventListener('pageshow', event => {","cancel();","if (event.persisted) return;",
        "frame = window.requestAnimationFrame(sync);","window.addEventListener(type, sync, true);",
        "function sync() {","cancel();","const requested = page.valueAsNumber;",
        "refresh(byId('sector'), 'change');","Number.isSafeInteger(requested) && requested > 1",
        "Number(page.max)","refresh(page, 'change');","refresh(byId('q'), 'input');",
        "refresh(byId('delay'), 'input');",
    ]
    pos=0
    for piece in ordered:
        pos=js.index(piece,pos)+len(piece)
    require(digest(js)==V2,"changed listener requires independent review")


def trace(events,rev):
    """Model pending callbacks, including v1's hidden frame. No browser or JS execution."""
    pending=draws=0
    for event in events.split():
        if rev==2 and event in {"show","cached","hide"}:
            pending=0
        if event=="show":
            pending+=1
        if event=="frame" or (rev==2 and event in {"keydown","pointermove","pointerdown"}):
            draws+=pending
            pending=0
    return draws,pending


def sequences():
    flaw="show hide cached frame"
    require(trace(flaw,1)==(1,0),"lost earlier race")
    tests={flaw:0,"show hide frame":0,"cached frame":0,"show cached frame":0,
           "show show frame":1,"show frame hide cached frame":1,
           "show frame hide show frame":2,"hash frame":0,"show frame hash frame":1}
    for event in ("keydown","pointermove","pointerdown"):
        tests["show "+event+" frame"]=1
        tests["show "+event+" hide cached frame"]=1
        tests["show hide cached "+event+" frame"]=0
    for events,expected in tests.items():
        require(trace(events,2)==(expected,0),events)
    # The stock redraw sets page and its maximum before the optional second change.
    pages=[(None,7,1),(float("nan"),7,1),(-2,8,1),(0,3,1),(1,7,1),(2.5,7,1),
           (2,7,2),(8,3,3),(3,0,1),(2**53-1,8,8),(2**53,8,1)]
    for value,maximum,wanted in pages:
        valid=isinstance(value,int) and 1<value<=2**53-1
        result=min(value,maximum or 1) if valid else 1
        require(result==wanted,"stock page model")
    return len(tests),len(pages)


def hostile(js):
    rejected=0
    def reject(fn,*args):
        nonlocal rejected
        try:
            fn(*args)
        except ValueError:
            rejected+=1
        else:
            raise ValueError("modified input accepted")

    for suffix in ("fetch('/probe')","localStorage.clear()","history.back()","document.cookie",
                   "event.key","byId('q').value","void 0"):
        reject(listener,js+"\n"+suffix)
    for line in ("if (event.persisted) return;","window.addEventListener('pagehide', cancel);",
                 "window.removeEventListener(type, sync, true);","window.cancelAnimationFrame(frame);"):
        reject(listener,js.replace(line,""))
    name="Holdings"
    before=(P["FROZEN"]/(name+".html")).read_bytes().decode("utf8")
    after=before.replace("script-src ","script-src "+token(js)+" ",1)
    after=after.replace("</body>","<script>"+js+"</script>\n</body>",1)
    P["verify"](name,before,after,js)
    for old,new in [(token(js),token("other")),(js,js+" "),(token(js),token(js)+" 'unsafe-inline'"),
                    ("Stocks.html","Unreviewed.html"),("</body>",'<script src="x"></script></body>'),
                    ("default-src 'none'","default-src 'self'"),("</body>",'<input id="q"></body>')]:
        require(old in after,"invalid negative fixture")
        reject(P["verify"],name,before,after.replace(old,new,1),js)
    return rejected


def run():
    old=(VIS/"v1"/"history.js").read_text("utf8").strip()
    require(digest(old)==V1 and "pagehide" not in old,"unexpected earlier listener")
    js=(VIS/"history.js").read_text("utf8").strip()
    listener(js)
    traces,pages=sequences()
    return {"csp":token(js),"candidate_sha256":P["trial"](js),"rejected":hostile(js),
            "modeled_traces":traces,"modeled_pages":pages}


if __name__=="__main__":
    print(run())
