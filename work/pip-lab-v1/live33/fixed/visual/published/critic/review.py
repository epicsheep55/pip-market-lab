"""Static publication receipt. Run with Python 3.12 -B -I -S from any folder."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve()
VIS=HERE.parents[2]
BASE=HERE.parents[7]/"outputs/Pip-Strategies"
SEALED=VIS.parents[0]/"operator/study"
closed=run_path(str(VIS/"closed/critic/review.py"))
nav=run_path(str(VIS/"publication/critic/check.py"))
need=closed["need"]
P,E,R="PriceComparison.html","EightDollars.html","Roadmap.html"
HASH={P:"ecd577f270d913d84a6687a34618d4c92f6f980f3489ecc0bea77f6102bb12c1",
      E:"8e6eaa9473e1828367a8c861a04ede8404f486955678ef4f704dc919b3ec805e",
      R:"92ee818dc74727be8464cff665deb439947dc8126ef0d1ee23acb02262117b0e"}


def roadmap(html):
    doc=nav["Markup"](html)
    anchors=[a for a in doc.anchors if a[1] is not None]
    need([(a[1],"".join(a[2])) for a in anchors]==[
        (P,"Results ↗"),(E,"$8 sizing ↗"),
        (P,"Price comparison ↗"),(E,"The $8 test ↗"),("PriceChecks.html","Earlier 12 watch-only scans ↗")],"caption or destination")
    need('class="readout" aria-label="30 December price study"><span><b>30 Dec</b> · 5 entry checks · 0 price pairs</span>' in html,"wrong headline")
    for i,(_,_,_,chain) in enumerate(anchors):
        if i<2:
            need(chain[-3][1].get("class")=="readout","misplaced quick links")
        else:
            need(chain[-2][1].get("id")=="references" and chain[-3][0]=="aside","misplaced links")
        for tag,d in chain:
            need(tag not in ("template","details") and not set(d)&{"hidden","inert","target","onclick","download"}
                 and d.get("aria-hidden")!="true" and not nav["HIDE"].search(d.get("style","")),"hidden or redirected")
    need(html.count("<script>")==1 and "default-src 'none'" in html and "base-uri 'none'" in html,"offline policy")
    need(not re.search(r"<(?:link|iframe|object|embed|form)\b|@import|url\s*\(|fetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|https?:|file:",html,re.I),"external resource")
    model=json.JSONDecoder().raw_decode(html.split("const model=",1)[1])[0]
    paths=list(model["links"].values())
    need(len(paths)==45 and len(set(paths))==43 and all(re.fullmatch(r"(?:\.\./\.\./)?[\w.-]+(?:/[\w.-]+)*",x)
         and ".." not in x.removeprefix("../../") for x in paths),"non-portable evidence references")
    need(model["asof"]=="Paper only · 30 Dec 2026 UTC" and [(model["steps"][n]["gone"],model["steps"][n]["n"])
         for n in (0,3)]==[(1,4),(0,100)],"roadmap dates or credit")
    need("Read the 01:00–01:30 UTC market check"==model["steps"][0]["proof"] and
         "What happened in the 01:00–01:30 UTC sample?" in html and "Earlier 15 minutes" in html and
         "Earlier sample · What changed between visits?" in html,"ambiguous sample")


def run():
    pages={}
    for name,digest in HASH.items():
        path=BASE/name
        need(path.resolve()==path,"publication redirected")
        raw=path.read_bytes()
        need(sha256(raw).hexdigest()==digest,"unreviewed publication "+name)
        pages[name]=raw.decode("utf-8")
    roadmap(pages[R])
    # Recompute the sealed results and check the original tables. Require that
    # only the two reviewed prose substitutions separate these pages from them.
    p,e=[(VIS/"closed"/name).read_bytes().decode("utf8") for name in (P,E)]
    closed["check"](p,e)
    need(p.replace("Two exceeded the price impact limit. One route was refused and one used the wrong pool. One check has no specific reason on record.",
                   "Two exceeded the 1% price impact limit. One failed the route check and one failed the pool check. One check had no specific reason on record.")==pages[P],"comparison drift")
    need(e.replace("Both examples use 5% of the assumed equity under the balance plan.",
                   "At 5%, the $10 reference and the $8 balance plan need different order sizes.")==pages[E],"sizing drift")
    plan=(SEALED/"Registered.md").read_bytes()
    need(sha256(plan).hexdigest()==json.loads((SEALED/"one/Research.json").read_bytes())["plan"]
         and b"impact within 1%" in plan,"impact threshold")
    reasons=[(c["position"],r["slot"],r["attempt"]["reason"])
             for c in json.loads((SEALED/"one/Observations.json").read_bytes())["cycles"]
             for r in c["rows"] if r["attempt"]]
    need(reasons==[(1,2,"entry_route_refused"),(1,3,"entry_wrong_pool"),(4,3,"entry_response"),
                   (7,2,"entry_impact"),(10,3,"entry_impact")],"refusal order")
    rejected=closed["negative"](pages[P],E)+closed["negative"](pages[E],P)
    print("PASS three frozen pages, six reciprocal links and two shortcuts, sealed tables, credit and dates,",rejected,"rejections")
    print("PASS ordinal correction. Check 3 lacks specifics. Check 5 was impact.")
    return True


if __name__=="__main__":
    run()
