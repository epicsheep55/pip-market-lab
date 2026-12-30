"""Read archived files for the Dec 30 cutoff. No app, provider, or future data."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
from datetime import datetime
import json
import re

B = Path(__file__).resolve().parents[2]
OP = B/"operator"
Y = OP/"yearend"
T = B/"validation"
R = OP/"roadmap"
V = R/"final4b"
L = OP/"later"

def check(cond, explanation):
    if not cond:
        raise ValueError(explanation)

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def load(path, pin=None):
    raw = path.read_bytes()
    if pin:
        check(sha256(raw).hexdigest()==pin,path.name)
    return json.loads(raw)

def pins(folder, manifest):
    for name,expected in manifest.items():
        target=(folder/name).resolve()
        check(target.is_relative_to(B) and digest(target)==expected,name)

def us():
    seal = load(Y/"Frozen.json","be4ea6a826e3a8d9b835102221f8563d9a63b945a1ae41d84f9d521c4ab36d4a")
    pins(Y,seal["files"])
    check(seal["research_only"] is True and len(seal["files"])==18,"frozen files")
    check(datetime.fromisoformat(seal["fixed"])<datetime.fromisoformat("2026-12-31T09:00:00Z"),"late freeze")
    session, = load(Y/"Calendar.json")["session"]
    check([session[k] for k in ("date","open","close")]==["2026-12-31","09:30","16:00"],"calendar")
    proof=load(Y/"Preflight.json")
    check(proof["tests"]==len(proof["checks"])==len(set(proof["checks"]))==75 and
          proof["fictional_only"] is True and proof["market_calls"]==proof["orders"]==0,"fictional tests")
    route=B/"routing/yearend"
    guard=load(route/"Seal.json")
    check(guard["observations_used"]==0,"selector")
    for name,h in guard["sha256"].items():
        base = OP/"paper" if name.startswith("forward/") else OP if name.startswith("yearend/") else route
        check(digest(base/name)==h,name)
    cost=B/"costs/yearend"
    fee=load(cost/"Freeze.json")
    pins(cost,fee["sha256"])
    check(fee["operator_plan_sha256"]==digest(Y/"Plan.md"),"cost basis")
    t=fee["tests"]
    check(t["synthetic"] and t["study_observations"]==t["qualifying_sales"]==0 and
          t["decimal_grid_cases"]==600 and t["short_bid_status"]=="unpriced","fee scope")
    check(t["quantity"]>t["short_bid_units"],"quantity check")
    print("US: 18 file hashes, 75 fictional controls, selector and costs tied to same plan.")

def taiwan():
    receipt=load(T/"first/source.json","6b6680116fc1a0f468a81f155a612f3ca291eab800771797f262655db957b5ae")
    pins(T/"first",receipt["hashes"])
    target=load(T/"portfolio/Result.json","32ec8bb41c69870cc82d30590b5dae13d15abe17027e1388f77a31954800ba5b")
    check(target["plan_sha256"]==digest(T/"portfolio/Plan.md") and
          target["baseline_sha256"]==receipt["hashes"]["rows.jsonl"],"selection inputs")
    rows = [json.loads(line) for line in (T/"first/rows.jsonl").read_bytes().splitlines()]
    check(len(rows)==len({r["symbol"] for r in rows})==1406,"listing count")
    check(all((r["asof"],r["country"],r["venue"])==("2026-12-30","TW","XTAI") for r in rows),"date or venue")
    common=[r for r in rows if r["kind"]=="common"]
    base=[r for r in common if r["currency"]=="TWD" and r["price_kind"]=="close" and D(r["price"] or 0)>0
          and type(r["volume"]) is int and r["volume"]>0]
    check(len(common)==1091 and len(base)==target["eligible"]==1075,"eligible universe")
    codes=sorted(r["symbol"] for r in base)
    raw=(json.dumps(codes,separators=(",",":"))+"\n").encode("ascii")
    check(sha256(raw).hexdigest()==target["reference_symbols_sha256"],"reference membership")
    ranked=sorted(base,key=lambda r:(-D(r["price"])*r["volume"],r["symbol"]))
    for rank,(x,y) in enumerate(zip(ranked[:10],target["picks"],strict=True),1):
        check(all(x[k]==y[k] for k in ("symbol","name","price","volume")) and rank==y["rank"]
              and D(y["liquidity_twd"])==D(x["price"])*x["volume"]
              and D(y["weight_pct"])==10 and y["target_price"] is None,"ranking")
    check(target["status"]=="pending" and target["target_day"]=="2026-12-31" and
          target["verified_pairs"]==target["orders"]==target["simulated_fills"]==0,"pending only")
    for group,n in (("basket",10),("reference",1075)):
        result=target["comparison"][group]
        check(result["total"]==result["missing"]==n and result["observed"]==0 and result["mean_pct"] is None,group)
    print("Taiwan: 10/10 baseline names reconstructed from 1,075 common shares. All follow-ups pending.")

def roadmap():
    snap=load(V/"Evidence.json","64b3e4d8c4d47649391929ed0b9ea3dda5f8c2ed6441b2e70b15157d51d25a97")
    check(digest(V/"Roadmap.html")==load(V/"Published.json")["sha256"]==
          "456f887d85e2b75a4c4c27d1307f3858f9be76dcc7ba53bcfb1b5c3656075e8e","prior edition")
    pins(L,snap["later"]["source"])
    steps=load(B.parent/"progress50/steps/Next.json","302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b")
    gates=[[s["gone"],s["n"]] if s.get("n") else None for s in steps["steps"]]
    check(gates==snap["gates"]==[[1,4],[0,1],[0,1],[0,100],[0,4],None],"milestones")
    sizes=load(L/"Sizes.json")
    check(len(sizes["attempts"])==5 and all(a["votes"]["MACRO_CHIEF"] is False for a in sizes["attempts"])
          and sizes["gate_change"]==sizes["paper_sales"]==0,"no eligible example")
    income=load(R/"Income.json",snap["income"])
    totals=income["counts"]
    check((totals["completed"],totals["overall"],totals["withheld"])==(34,0,2),"long-run target")
    for k,hits in [("standard",13),("stress",12)]:
        check((income[k]["at_target"],income[k]["months"])==(hits,126),k)
    agreement=load(L/"Agreement.json")
    accounts=load(L/"Monthly.json")["accounts"]
    check(agreement["verified_monthly_targets"]==4*len(accounts)==32 and
          agreement["month_results"]==8*len(accounts)==64,"agreement")
    for bps in ("5","20"):
        averages=[]
        for name,settings in accounts.items():
            x=settings[bps]
            delta=[m["net"] for m in x["months"]]
            check(len(delta)==4 and max(delta)<4000 and sum(delta)<16000,"4k target")
            check(abs(sum(delta)-max(delta)-x["without_best"])<1e-7 and x["without_best"]<=0,"dependence")
            averages.append((sum(delta)/4,name))
        check(max(averages)[1]=="defensive","ranking")
    check([snap[k] for k in ("stock_reads","complete_intervals","reference_priced","news_pairs")]==[5,2,7,0],"closed study")
    labels=re.findall(r'role="progressbar" aria-label="([^"]+)" aria-valuemin="0" aria-valuemax="(\d+)" aria-valuenow="(\d+)"',
                      (V/"Roadmap.html").read_text(encoding="utf-8"))
    check([(int(n),int(d)) for _,d,n in labels]==[(1,4),(0,100),(5,6),(2,3),(32,32),(64,64),
          (0,4),(2,2),(10,10),(20,20),(7,12),(0,3),(0,34),(13,126),(12,126)],"dated bars")
    print("Earlier edition: 15 bars, six gates, no gain in $8 progress, no $4,000 average.")

if __name__=="__main__":
    us()
    taiwan()
    roadmap()
