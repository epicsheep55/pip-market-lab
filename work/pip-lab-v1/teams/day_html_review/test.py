"""In-memory tests of both report editions. No real observation files or generated pages."""
from base64 import b64encode, b64decode
from collections import Counter
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import sys

HERE=Path(__file__).resolve().parent
V=SimpleNamespace(**run_path(str(HERE/"verify.py")))
FIXTURE_PIN="c78f2a23aed57689c608f7be4a8945f23a77007fd37cbfe79ce1bfdcc89674e3"
FIXTURE=V.LAB/V.DAY_CHECK/"test.py"
V.pinned(FIXTURE,FIXTURE_PIN)
F=SimpleNamespace(**run_path(str(FIXTURE)))
FONT_FILE=V.ROOT/"outputs/Pip-Replay/Start.html"
FONT_PIN=V.ROUTES["../Pip-Replay/Start.html"]
FONT_TEXT=V.DATA_FONT.findall(V.pinned(FONT_FILE,FONT_PIN).decode())[0]
V.require(V.digest(b64decode(FONT_TEXT,validate=True))==V.FONT,"font in historical replay")
SCRIPTS=("core.js","decisions.js","prices.js","setup.js","navigate.js")
JS="\n".join(V.pinned(V.STAGE/f).decode() for f in SCRIPTS)
NAMES={5:"First.html",10:"Start.html"}
SCRIPT='<script type="application/json" id="observations">'


def make_page(obj):
    html=V.pinned(V.STAGE/"page.html").decode()
    style=V.pinned(V.STAGE/"page.css").decode().replace("@@FONT@@",FONT_TEXT)
    return html.replace("@@CSS@@",style).replace("@@JS@@",JS).replace(
        "@@OBSERVATIONS@@",V.encode(obj).decode().strip()).encode()


def build_costs(i,empty=False):
    def cell(entries):
        return dict(n=len(entries),plans=dict(Counter(k for k,s in entries)),recorded=dict(Counter(s for k,s in entries)))
    direct=[] if empty else [(f"p{k}","bound") for k in (420000,620000,820000,700000)]
    wrapped=[] if empty else [("p700000","unbound"),("unknown","bound"),("p620000","history"),("p420000","tie")]
    out={}
    for group in V.GROUPS:
        extra = [("p620000","bound")] if not empty and group=="all_approvals" else []
        out[group]=dict(usdc=cell(direct+extra),wrapped=cell(wrapped),other=cell([]),elsewhere=cell([]))
    return out


def project(hist,grid):
    results={}
    for label,item in grid.items():
        totals=dict(unknown=0,room=0,smaller=0,impossible=0)
        for key,n in hist.items():
            if key=="unknown":
                totals["unknown"]+=n
                continue
            offered=int(key[1:])
            fee=item["exit_nano"]
            debit=item["entry_nano"]
            p=min(offered,(820000000-debit)//1000)
            amount=p*1000
            if p<420000 or (amount*97-100*fee)<=85*(amount+debit) or (amount-2*fee)*20<19*amount:
                totals["impossible"]+=n
            else:
                totals["room" if p==offered else "smaller"]+=n
        results[label]=totals
    return results


def sample(n,mode,tools):
    d,edition,leaf,stamp=V.DATES[n]
    at=V.datetime.fromisoformat(stamp).timestamp()
    mem,pins=F.fixture(edition,mode)
    day=tools.day
    rec,path,extra,lot,parent=V.get_sources(n)
    def put(key,value):
        mem[key]=V.encode(value)
        return V.digest(mem[key])
    # Include a repeated approval without changing the first approved review per pool.
    original=V.decode(mem[parent])
    size_rows=[]
    for i,ref in enumerate(original["ids"]):
        if ref=="missing":
            continue
        filename=f"screen_size/Block-{i}.json"
        row=V.decode(mem[filename])
        if row["result"]["scan"]["rows"]:
            row["result"]["scan"]["approvals"]+=1
        h=put(filename,row)
        original["ids"][i]=h
        result=row["result"]
        size_rows.append(result)
        put(f"screen_size/Audited-period-{i}.json",dict(method=V.SCREEN,validator=day.SIZE_METHOD,source=h,
             counts=tools.day_tools.size.verify(result)))
    original["summary"]=tools.day_tools.size.combine(size_rows)
    pins[2]=put(parent,original)
    put(f"screen_size/Audited-summary-{n}.json",dict(method=V.SCREEN,validator=day.SIZE_METHOD,
        source=pins[2],counts=tools.day_tools.size.verify(original["summary"]) if size_rows else {}))
    audit=day.inspect(day.Sources(mem),tools.day_tools,edition,pins,at)
    V.require(audit["mode"]=="synthetic controls","fixture mode")
    audit["mode"]="released aggregate review"  # only in this private in-memory mapping
    rec_hash=put(rec,audit)
    ids=[]
    rows=[]
    for i,h in enumerate(original["ids"]):
        if h=="missing" or (mode=="mixed" and i==1):
            ids.append("missing")
            continue
        counts=build_costs(i,mode=="empty" or (mode=="mixed" and i==3))
        rows.append(counts)
        start=V.PRICE_CLOCK+7200*i
        ids.append(put(f"first_cost/Block-{i}.json",
              dict(index=i,pin=V.FIRST,parent=h,start=start,end=start+7200,counts=counts)))
    counts=F.sum_dicts(rows) if rows else None
    projections=({g:{k:project(counts[g][k]["plans"],tools.grid) for k in ("usdc","wrapped")} for g in V.GROUPS}
                 if rows else None)
    cost_hash=put(extra,dict(ids=ids,pin=V.FIRST,available=len(rows),parent=pins[2],counts=counts,projections=projections))
    proof=put(f"first_cost/Review-whole{n}.json",dict(validator=V.PINS[V.COST_REPLICA+"replica.py"],study=V.FIRST,
          inputs=ids,parent_ids=original["ids"],verified_blocks=len(rows),checked=cost_hash))
    obj={k:audit[k] for k in ("decisions","quote_lots","screen_size")}
    obj.update(mode="published",n=n,detail=V.decode(mem[path])["complete"],
               costs=dict(available=len(rows),missing=[i for i,h in enumerate(ids) if h=="missing"],
                          counts=counts,projections=projections,thresholds=tools.grid),links=V.exact_links(n))
    return dict(obj=obj,html=make_page(obj),sources=mem,proof=proof,pins=(rec_hash,pins[0],cost_hash),n=n,at=at)


def check(sample,tools,**changes):
    html=changes.get("html",sample["html"])
    digests=[changes.get("digest",V.digest(html)),*changes.get("pins",sample["pins"])]
    return V.review(html,changes.get("filename",NAMES[sample["n"]]),digests,tools,
                    changes.get("proof",sample["proof"]),synthetic=changes.get("sources",sample["sources"]),
                    clock=changes.get("clock",sample["at"]))


def run():
    V.require(sys.version_info[:2]==(3,12) and __debug__,"Python 3.12")
    tools=V.methods()
    accepted={}
    rejected=[]
    def refuse(label,call):
        try:
            call()
        except ValueError:
            rejected.append(label)
        else:
            raise ValueError("bad input accepted: "+label)
    for n in (5,10):
        for mode in ("complete","empty","missing","mixed"):
            x=sample(n,mode,tools)
            out=check(x,tools)
            obj=x["obj"]
            V.require(out["scope"]=="synthetic only" and len(out["links"])==10 and out["thresholds"]==54,"release identity")
            windows=obj["screen_size"]["windows"]
            V.require(windows[0]["start"]=="2026-12-28T02:00:00Z" and
                      windows[-1]["end_exclusive"]==("2026-12-28T12:00:00Z" if n==5 else "2026-12-28T22:00:00Z"),
                      "size clock")
            V.require(obj["quote_lots"]["start"]=="2026-12-28T01:30:00Z" and obj["decisions"]["start"]=="2026-12-27T23:10:00Z",
                      "study entry times")
            if mode=="mixed":
                V.require(obj["screen_size"]["missing"]==[2] and obj["costs"]["missing"]==[1,2],"nested coverage")
            if mode=="missing":
                V.require(obj["costs"]["counts"] is obj["costs"]["projections"] is obj["detail"]["totals"] is None,
                          "missing study blanks")
            if mode=="empty":
                V.require(obj["costs"]["counts"]["first"]["usdc"]["n"]==obj["detail"]["totals"]["rows"]==0,
                          "zero measurements")
            if mode=="complete":
                q=obj["costs"]["counts"]
                V.require(sum(v["n"] for v in q["approved"].values())==8*n and
                          sum(v["n"] for v in q["all_approvals"].values())==9*n,"first versus repeated approvals")
                refuse(f"{n}: before earliest release",lambda:check(x,tools,clock=x["at"]-.001))
                refuse(f"{n}: swapped edition filename",lambda:check(x,tools,filename=NAMES[15-n]))
                V.require(check(x,tools,proof=None)["proof_pinned"] is False,"optional proof digest")
            accepted[f"{n}/{mode}"]=dict(first_eligible_utc=out["earliest_utc"],windows=out["recorded"],
                    missing_cost_windows=out["missing_cost_periods"],source_files=len(out["sources"]),
                    synthetic_html_sha256=out["html_sha256"],first_decision=obj["decisions"]["start"],
                    first_quote_window=obj["quote_lots"]["start"],first_cost_window=windows[0]["start"])
    x=sample(5,"complete",tools)
    files=x["sources"]
    receipt,day,cost=x["pins"]
    refuse("wrong page digest",lambda:check(x,tools,digest="d"*64))
    refuse("wrong independent review digest",lambda:check(x,tools,pins=["a"*64,day,cost]))
    refuse("wrong day digest",lambda:check(x,tools,pins=[receipt,"a"*64,cost]))
    refuse("wrong cost digest",lambda:check(x,tools,pins=[receipt,day,"a"*64]))
    refuse("wrong proof digest",lambda:check(x,tools,proof="e"*64))
    refuse("invalid path",lambda:V.page_for("outputs/other/First.html","a"*64))
    refuse("unapproved proof folder",lambda:V.page_for("work/pip-lab-v1/day_view/proof-111111111111/First.html","a"*64))
    refuse("unknown page identity",lambda:V.page_for("outputs/Pip-Day/Index.html","a"*64))
    refuse("protocol-relative path",lambda:V.page_for("//invalid/First.html","a"*64))
    expected=V.digest(x["html"])
    V.page_for("outputs/Pip-Day/First.html",expected)
    V.page_for(f"work/pip-lab-v1/day_view/proof-{expected[:12]}/First.html",expected)
    def mutate(payload,path,value):
        updated=V.decode(V.encode(payload))
        here=updated
        for k in path[:-1]:
            here=here[k]
        here[path[-1]]=value
        V.require(V.encode(updated)!=V.encode(payload),"ineffective mutation")
        return updated
    def edit(label,path,value):
        new=make_page(mutate(x["obj"],path,value))
        refuse(label,lambda:check(x,tools,html=new))
    for name,path,value in [
        ("unreleased mode",["mode"],"mixed"),
        ("boolean period count",["n"],True),
        ("private field",["wallet_address"],"fictional"),
        ("unexpected field inside data",["screen_size","groups","first","external"],1),
        ("clock moved",["decisions","windows",0,"end_exclusive"],"2026-12-27T23:31:00Z"),
        ("all votes miscounted",["decisions","votes","all_eight_and_ten"],0),
        ("altered distribution",["detail","windows",0,"histogram",10],0),
        ("quote anchor double count",["quote_lots","groups","approved","anchors"],40),
        ("sale amount category lost",["quote_lots","groups","risk","follow_up_15_30","smaller_unsold"],0),
        ("changed size marked unchanged",["screen_size","groups","quoted","profiles","170_both","recorded","changed"],0),
        ("setup availability changed",["costs","available"],4),
        ("missing period invented",["costs","missing"],[2]),
        ("repeated approvals omitted",["costs","counts","all_approvals","usdc","n"],20),
        ("setup bound off by one",["costs","thresholds","s60_w170_n2_t0","minimum"],693025),
        ("blank bound to zero",["costs","thresholds","s60_w170_n2_t90","first_feasible"],0),
        ("changed classification",["costs","projections","first","usdc","s60_w170_n2_t0","impossible"],0),
        ("presentation links absent",["links"],[]),
        ("alternate study edition",["links",2,1],V.PREFIX+"day/Summary-14.json"),
        ("extra path",["links",3,1],"../../elsewhere/test.json"),
        ("percent-encoded traversal",["links",3,1],V.PREFIX+"%2e%2e/private"),
        ("external target",["links",0,1],"https://invalid.example/"),
        ("script URL",["links",0,1],"javascript:void(0)"),
        ("unsafe title",["links",0,0],"<script></script>"),
        ("wrong title with correct URL",["links",0,0],"Cost verification"),
    ]:
        edit(name,path,value)
    for label,needle,repl in (
        ("duplicate payload key",SCRIPT+"{",SCRIPT+'{"n":5,'),
        ("extra data block","</body>",SCRIPT+"{}</script></body>"),
        ("extra script","</body>","<script>1</script></body>"),
        ("network read","<script>'use strict'","<script>fetch('x');'use strict'"),
        ("persistent state","<script>'use strict'","<script>localStorage.getItem('x');'use strict'"),
        ("automatic navigation","<script>'use strict'","<script>location.href='x';'use strict'"),
        ("phone home CSS","</style>","@import 'x';</style>"),
        ("external media","<body>","<body><img src='//invalid/'>"),
        ("event handler","<body>",'<body onload="1">'),
        ("form submission","<body>","<body><form></form>"),
        ("changed CSP","connect-src 'none'","connect-src *"),
        ("no evidence limitation","Public research only","Offline"),
        ("broken skip target",'href="#report"','href="#missing"'),
        ("hidden script source","<script>'use strict'",'<script src="local.js">'),
        ("changed font",FONT_TEXT,b64encode(b"changed").decode()),
    ):
        alt=x["html"].replace(needle.encode(),repl.encode(),1)
        V.require(alt!=x["html"],"test token not present "+label)
        refuse(label,lambda:check(x,tools,html=alt))
    for rel in (V.DAY_CHECK+"First.json","day/Summary-5.json","quote_lots/Pair-0.json",
                "screen_size/Audited-period-1.json","first_cost/Block-4.json","first_cost/Review-whole5.json"):
        kept=files.copy()
        kept.pop(rel)
        refuse("missing "+rel,lambda:check(x,tools,sources=kept))
    # Re-issue upstream hashes to make the inner arithmetic and clock checks do the work.
    rel=V.DAY_CHECK+"First.json"
    bad=files.copy()
    bad[rel]=V.encode(mutate(V.decode(bad[rel]),["decisions","votes","approvals"],99))
    refuse("re-signed combined totals",lambda:check(x,tools,sources=bad,pins=[V.digest(bad[rel]),day,cost]))
    review="first_cost/Review-whole5.json"
    for key,value in (("validator","a"*64),("verified_blocks",4),("checked","a"*64),("parent_ids",[])):
        bad=files.copy()
        bad[review]=V.encode(mutate(V.decode(files[review]),[key],value))
        refuse("relinked setup proof "+key,lambda:check(x,tools,sources=bad,proof=V.digest(bad[review])))
    for name,path,val in (
        ("block parent",["parent"],"a"*64), ("block time",["start"],V.PRICE_CLOCK+1),
        ("block number",["index"],1), ("block design",["pin"],"a"*64),
        ("cost cell",["counts","approved","usdc","n"],1),("private field in cost block",["extra"],42),
    ):
        altered,h=F.altered(files,[receipt,day,cost],"first_cost/Block-0.json",path,val)
        refuse("relinked "+name,lambda:check(x,tools,sources=altered,pins=h,proof=V.digest(altered[review])))
    for name,path,val in (
        ("cost period",["ids",0],"missing"),("count",["available"],3),("screen digest",["parent"],"c"*64),
        ("classification",["projections","quoted","usdc","s60_w170_n2_t0","room"],0),
        ("raw count",["counts","all_approvals","usdc","n"],0),
    ):
        altered,h=F.altered(files,[receipt,day,cost],"first_cost/Summary-5.json",path,val)
        refuse("relinked summary "+name,lambda:check(x,tools,sources=altered,pins=h,proof=V.digest(altered[review])))
    return dict(scope="Fictional reports in memory only, with static scripts and an independently pinned local font. No real release or browser.",
                positive=accepted,negative_cases=len(rejected),rejected=rejected,
                checker_sha256=V.digest((HERE/"verify.py").read_bytes()),suite_sha256=V.digest(Path(__file__).read_bytes()),
                synthetic_fixture_method=FIXTURE_PIN,threshold_table=V.PINS[V.COST_REPLICA+"thresholds.json"],
                static_files={f:V.digest(V.pinned(V.STAGE/f)) for f in ("page.html","page.css",*SCRIPTS)})


if __name__=="__main__":
    print(json.dumps(run(),indent=2,sort_keys=True))

