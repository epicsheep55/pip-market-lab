"""Read only sealed local records. Run with Python 3.12 -B -I -S."""
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import itertools as it
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PRIOR = HERE.parent/"company_only"
OUT = HERE/"results"
SEAL = HERE/"Seal.json"


def need(condition, why):
    if not condition:
        raise ValueError(why)


def sha(file):
    need(file.resolve()==file and file.is_relative_to(LAB), "input path")
    return hashlib.sha256(file.read_bytes()).hexdigest()


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def save(path, rows):
    need(path.resolve()==path and path.parent in (HERE, OUT), "output location")
    if path.suffix==".json":
        blob = (json.dumps(rows,indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")
    else:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        blob = buf.getvalue().encode("ascii")
    if not path.exists():
        with path.open("xb") as f:
            f.write(blob)
    need(blob==path.read_bytes(), "changed artifact "+path.name)
    return sha(path)


def previous(name):
    with (PRIOR/"results"/(name+".csv")).open(encoding="ascii",newline="") as f:
        return list(csv.DictReader(f))


def pins():
    fixed = {PRIOR/"results/Evidence.json":"542f8be59dab6db9fcc29ec979dc4a08697370fbb7e47897f0cc1b6a8e9904a9",
             HERE/"Freeze.json":"1b9f8a8a55741aaa879aeabe1f91d3a0d5f3b0780c2a24f2fe6d7cdcdae5a486"}
    data = json.loads((PRIOR/"results/Evidence.json").read_bytes())
    fixed[PRIOR/"Seal.json"] = data["seal"]
    fixed[HERE/"Plan.md"] = json.loads((HERE/"Freeze.json").read_bytes())["plan"]
    for key,digest in json.loads((PRIOR/"Seal.json").read_bytes())["files"].items():
        fixed[LAB/key] = digest
    for k,digest in data["csv_sha256"].items():
        fixed[PRIOR/"results"/(k+".csv")] = digest
    for filename, expected in fixed.items():
        need(sha(filename)==expected, "source drift "+filename.name)
    for file in (HERE/"model.py",HERE/"run.py",HERE/"tests.py",HERE.parent/"compound_pay/Plan.md"):
        fixed[file] = sha(file)
    return {k.relative_to(LAB).as_posix():v for k,v in fixed.items()}


def phase(rows):
    total = lambda k: math.fsum(r[k] for r in rows)
    return dict(months=len(rows),opening=rows[0]["opening"],closing=rows[-1]["closing"],gain=total("gain"),
                gains4k=sum(r["gain"]>=4000. for r in rows),losses=sum(r["gain"]<0 for r in rows),
                worst=min(r["gain"] for r in rows),worst_month=min(rows,key=lambda r:r["gain"])["month"],
                fees=total("fees"),paid=total("paid"),full=sum(r["paid"]==4000. for r in rows),
                partial=sum(0<r["paid"]<4000. for r in rows),zero=sum(r["active"] and not r["paid"] for r in rows),
                misses=sum(r["active"] and r["paid"]<4000. for r in rows),
                short=total("bill_short"),minimum=min(r["daily_min"] for r in rows),
                under_floor=sum(r["under_floor"] for r in rows),
                buys=sum(r["buys"] for r in rows),sales=sum(r["sales"] for r in rows),
                closures=sum(r["closures"] for r in rows))


def summary(b):
    rows = b.months
    a = [r for r in rows if r["active"]]
    last = rows[-1]
    first = lambda pred: next((r["bill_date"] for r in a if pred(r)),"")
    active_12 = phase(a[:12]) if len(a)>=12 else None
    keys = ("free","protected","realized","open_gain","exit_fee","drawdown","open_count","open_gross","open_basis")
    s = dict(**b.tags, **phase(rows), **{k:last[k] for k in keys},
             month12=rows[11]["closing"],month16=rows[15]["closing"] if len(rows)>=16 else None,
             trigger=b.trigger, trigger_value=b.trigger_value,cross=b.cross,cross_value=b.cross_value,
             trigger_realized=b.trigger_realized,lock_date=b.lock_date,
             lock_short=80000.-b.protected if b.lock_date else None,
             active=len(a),active_gain=math.fsum(r["gain"] for r in a) if a else None,
             active_gains4k=sum(r["gain"]>=4000. for r in a),active_losses=sum(r["gain"]<0 for r in a),
             active_worst=min((r["gain"] for r in a), default=None),
             active_low=min((r["daily_min"] for r in a),default=None),
             active_dd=b.phase_dd.pct if a else None,active_fees=math.fsum(r["fees"] for r in a),
             active_realized=b.realized-b.trigger_realized if a else None,
             gain12_active=active_12["gain"] if active_12 else None,
             paid12_active=active_12["paid"] if active_12 else None,
             first_bill=first(lambda r:True),first_paid=first(lambda r:r["paid"]>0),
             first_full=first(lambda r:r["paid"]==4000.),first_miss=first(lambda r:r["paid"]<4000.),
             longest=max((len(list(g)) for full,g in it.groupby(a,lambda r:r["paid"]==4000.) if full),default=0),
             worst_bill_short=max((r["bill_short"] for r in a),default=0.),
             max_settled_profit_gap=max(r["settled_profit_gap"] for r in rows),
             max_prior_gain_draw=max(r["prior_gain_draw"] for r in rows),
             prior_gain_used=max(0.,b.trigger_value-b.last) if a else None,
             short_all=4000.*len(rows)-b.paid,paid_while_losing=sum(r["paid"]>0 and r["gain"]<0 for r in a),
             **b.dd.describe("dd_"),**b.total_dd.describe("total_dd_"))
    need(abs(s["closing"]+s["paid"]-b.capital-s["gain"])<1e-6 and
         abs(s["realized"]+s["open_gain"]-s["gain"])<1e-6, "summary conservation")
    need(s["full"]+s["zero"]+s["partial"]==s["active"], "bill count")
    if a:
        need(abs(s["active_gain"]+s["trigger_value"]-s["paid"]-s["closing"])<1e-6, "active conservation")
    return s


def common_match(b, old, kind, n):
    rows = b.months[:n]
    last = rows[-1]
    now = dict(last, net=last["gain"])
    if kind=="account":
        now.update(phase(rows))
        now.update(cash=last["closing"],net=now["gain"],turnover=math.fsum(r["turnover"] for r in rows),
                   loss_months=now["losses"],goal_months=now["gains4k"])
    fields = ["net","fees","turnover","buys","sales","closures","drawdown"]
    fields.extend(("cash","loss_months","goal_months") if kind=="account" else ("opening","closing","daily_min","daily_max"))
    realize = kind=="account" or last["month"]=="2026-06"
    if realize:
        now["fees"] += last["exit_fee"]
        now["turnover"] += last["open_gross"]
        now["sales"] += last["open_count"]
        now["closures"] += last["open_count"]
    delta = {k:abs(now[k]-float(old[k])) for k in fields}
    for k,gap in delta.items():
        tol = 1e-8 if k=="drawdown" else 1e-5
        exact = k in ("buys","sales","closures","loss_months","goal_months")
        need(gap==0 if exact else gap<tol, "PIP287 "+str((b.tags,n,kind,k,gap)))
    return dict(**b.tags,kind=kind,n=n,end=last["month"],fields=len(fields),max_gap=max(delta.values()),
                correction=last["exit_fee"] if realize else 0.,extra_sales=last["open_count"] if realize else 0,
                net_value=last["closing"],prior_value=float(old["cash" if kind=="account" else "closing"]))


def score(digest):
    need(sha(SEAL)==digest and pins()==json.loads(SEAL.read_bytes())["files"],"code or data seal")
    m = module("model",HERE/"model.py")
    original = module("p287",PRIOR/"study.py")
    tests = module("tests",HERE/"tests.py").check(m)
    names,spans,archive = original.history()
    schedule, rederived, challenge = original.make_schedules(names,spans)
    need([{k:str(v) for k,v in r.items()} for r in rederived]==previous("Signals"),"signals")
    need(archive["performance_sessions"]==2637 and challenge["best_three"]==["NVDA","AMD","MU"],"sources")
    oldmo = {(r["strategy"],r["cost"],r["month"]):r for r in previous("Months")}
    oldac = {(r["strategy"],r["cost"],r["start"],int(r["months"])):r for r in previous("Accounts")}
    matches, traces, phases, orders, accounts, small, windows, positions = [],[],[],[],[],[],[],[]
    primary = ("drift","drift_no_best","qqq")
    tests_normal = it.product(m.STRATEGIES,m.FEES,m.POLICIES,["normal"],[0,60])
    tests_adverse = it.product(primary,m.FEES,["soft","lock","float"],["late","gap"],[0])
    for variant in it.chain(tests_normal,tests_adverse):
        b = m.run(spans,schedule,*variant)
        rows = b.months
        active = [r for r in rows if r["active"]]
        accounts.append(summary(b))
        orders.extend(b.trades)
        traces.extend(rows)
        for s in sorted(b.held):
            value = b.held[s]*spans[-1][-1][1][s]*(0.9 if b.trigger and b.trigger<"2026-06-30" and b.scenario=="gap" else 1.)
            positions.append(dict(**b.tags,ticker=s,units=b.held[s],basis=b.basis[s],market=value,
                                  reserve=1+b.rate*value,net=value*(1-b.rate)-1,
                                  gain=value*(1-b.rate)-1-b.basis[s]))
        blocks = dict(first12=rows[:12],first16=rows[:16],after12=rows[12:],through2025=rows[:-6],
                      final6=rows[-6:],eligible=active,first12eligible=active[:12],latereligible=active[12:],
                      eligible_through2025=[r for r in rows[:-6] if r["active"]])
        for label,part in blocks.items():
            if part:
                phases.append(dict(**b.tags,period=label,begin=part[0]["month"],end=part[-1]["month"],
                                   **phase(part),drawdown_to_date=part[-1]["drawdown"],
                                   realized_to_date=part[-1]["realized"],open_at_end=part[-1]["open_gain"],
                                   protected_at_end=part[-1]["protected"],free_at_end=part[-1]["free"]))
        if b.policy=="retain":
            head = (b.strategy,b.tags["cost"])
            if len(rows)==126:
                for n,r in enumerate(rows,1):
                    matches.append(common_match(b,oldmo[head+(r["month"],)],"month",n))
            matches.append(common_match(b,oldac[head+(b.tags["start"],len(rows))],"account",len(rows)))
    for st,cost in it.product(m.STRATEGIES,m.FEES):
        b = m.run(spans,schedule,st,cost,"lock","normal",0,8.)
        need(b.last==8. and not b.trades and not b.paid,"small control")
        small.append(summary(b))
    need(len(accounts)==156 and len(traces)==16056,"main coverage")
    OUT.mkdir(exist_ok=True)
    files = {}
    def publish(name, rows):
        files[name] = dict(rows=len(rows),sha256=save(OUT/(name+".csv"),rows))
    for key,rows in (("Months",traces),("Orders",orders),("Accounts",accounts),("Phases",phases),
                     ("Positions",positions),("Small",small)):
        publish(key,rows)
    print("Journal checked.",len(accounts),len(traces),len(orders),flush=True)
    for st,cost,policy,start in it.product(primary,m.FEES,("retain","soft","lock","float"),range(115)):
        b = m.run(spans,schedule,st,cost,policy,"normal",start)
        windows.append(summary(b))
        if policy=="retain":
            for n in (12,16):
                if n<=len(b.months):
                    matches.append(common_match(b,oldac[st,cost,b.tags["start"],n],"account",n))
    need(len(windows)==2760 and len(matches)==2636, "cohort or control count")
    publish("Cohorts",windows)
    publish("Controls",matches)
    need(pins()==json.loads(SEAL.read_bytes())["files"],"changed inputs")
    receipt = dict(files=files,seal=digest,archive=archive,challenge=challenge,signals=len(rederived),
                   controls=len(matches),control_fields=sum(r["fields"] for r in matches),
                   max_gap=max(r["max_gap"] for r in matches),missing_selected=0,tests=tests)
    print(save(OUT/"Evidence.json",receipt))


if __name__=="__main__":
    need(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
         sys.dont_write_bytecode and __debug__,"use Python 3.12 -B -I -S")
    if sys.argv[1:]==["seal"]:
        need(not SEAL.exists() and not OUT.exists(),"already frozen")
        print(save(SEAL,dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(),files=pins())))
    elif len(sys.argv)==3 and sys.argv[1]=="score":
        score(sys.argv[2])
    else:
        raise SystemExit("seal or score <seal sha256>")
