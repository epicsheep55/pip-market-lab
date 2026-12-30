"""Independent reconstruction from frozen archive prices. No simulator imports."""
from collections import Counter, defaultdict
import csv
from datetime import datetime
from decimal import Decimal
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
import json
from math import ceil, floor
from pathlib import Path
from zipfile import ZipFile
from check import MODELS, U, allocation

BASE = Path(__file__).resolve().parents[1]
SCALE = 10**10
MINIMUM = 5*U
FEES = {"zero":(0,0), "base":(20,0), "high":(50,0), "fixed":(20,50_000)}
MODES = ("allocation","minimums","settlement_halt","existing_cap")
TIMES = (8,16,100,1_000)
STARTS = tuple(x*U for x in TIMES)


def read(name):
    return json.loads((BASE/name).read_bytes())


def pairs():
    traces = read("../core/trace.json")["events"]["8/unsplit"]
    assert len(traces) == 164
    by_file = defaultdict(list)
    for e in traces:
        stamp = datetime.fromisoformat(e["time"])
        archive = e["name"] + stamp.strftime("-1h-%Y-%m.zip")
        by_file[archive].append((int(stamp.timestamp()), e["px"]))
    manifest = read("../core/data/manifest.json")
    path = BASE/"../core/data"/manifest["archive_relative_to_manifest"]
    for name, checks in by_file.items():
        assert sha256((path/name).read_bytes()).hexdigest() == manifest["sha256"][name]
        with ZipFile(path/name) as z:
            rows = csv.reader(z.read(name[:-4]+".csv").decode("ascii").splitlines())
            quotes = {int(r[0][:10]):int(Decimal(r[1])*10**8) for r in rows if int(r[8]) > 0}
        assert all(quotes[stamp] == px for stamp,px in checks)
    records = []
    for b,s in zip(traces[::2],traces[1::2]):
        assert b["name"]==s["name"] and b["event"]=="buy" and s["event"]=="sale"
        assert b["time"] < s["time"] and (not records or records[-1]["finish"] < b["time"])
        records.append(dict(name=b["name"],start=b["time"],finish=s["time"],
                            entry=b["px"],exit=s["px"]))
    result = dict(full=records,first41=records[:41],last41=records[41:])
    gain = [100,50,50,-50,-40,-30]
    for key, sequence in dict(step_down=[-10]*5, gap=[-50], crossing=[100,-50,100,25,-50,100,25],
                              gains_first=gain, losses_first=gain[::-1]).items():
        result[key] = [dict(name="artificial",start=str(j),finish=str(j),
                            entry=10**10,exit=(100+v)*10**8)
                       for j,v in enumerate(sequence,1)]
    return result


def buy(budget, price, bps, fixed):
    """Find the greatest affordable integer quantity by searching actual rounded debits."""
    def debit(q):
        gross = (q*price+SCALE-1)//SCALE
        fee = (gross*bps+9999)//10000+fixed
        return gross+fee,fee
    lo,hi = 0, budget*SCALE//price+1
    while hi-lo > 1:
        m = (lo+hi)//2
        if debit(m)[0] <= budget:
            lo = m
        else:
            hi = m
    assert debit(hi)[0] > budget
    if lo*price*85//(100*SCALE) < MINIMUM:
        return None
    paid,fee = debit(lo)
    assert paid <= budget
    return lo,paid,fee


def reconstruct(policy, start, tape, mode, cost):
    bp,f = FEES[cost]
    g,core = allocation(policy,start)
    initial_core = core
    settled = high = start
    booked = blocked = sweeps = paid = quarantined = stashed = open_net = 0
    refused_gross = None
    declined = Q(0)
    events = []
    for j,t in enumerate(tape,1):
        budget = min(g,820_000,settled//10) if mode=="existing_cap" else g
        e = dict(step=j,budget=budget,equity_before=settled)
        events.append(e)
        if mode=="allocation":
            spent = budget
            units = Q(budget-f,t["entry"])/(1+Q(bp,10_000))
            proceeds = floor(units*t["exit"]*(1-Q(bp,10_000))-f)
            assert units > 0 and proceeds >= 0
        else:
            purchase = buy(budget,t["entry"],bp,f)
            if not purchase:
                state = "cap_denied" if mode=="existing_cap" else "too_small"
                blocked += 1
                e.update(action=state,settled=settled,locked=core)
                continue
            q,spent,fee = purchase
            paid += fee
            gross = (q*t["exit"])//SCALE
            proceeds = max(0,gross*(10_000-bp)//10_000-f)
            if gross < MINIMUM:
                state = "unresolved_sale"
                refused_gross = gross
                stashed,open_net,g = g-spent,proceeds,0
                e.update(action=state,cash=stashed+core,locked=core,debit=spent,gross=gross,
                         indicative_net=proceeds)
                break
            paid += gross-proceeds
        booked += 1
        assert spent <= g
        gain = proceeds-spent
        g += gain
        settled += gain
        assert g+core == settled
        high = max(high,settled)
        cap,minimum = allocation(policy,high)
        transferred = minimum-core
        assert 0 <= transferred <= max(0,gain)
        sweeps += int(transferred > 0)
        g -= transferred
        core += transferred
        assert 0 <= g <= cap and core+g == settled
        declined = max(declined,Q(high-settled,high))
        state = "complete"
        if mode in {"settlement_halt","existing_cap"}:
            if Q(settled,high) <= Q(7,10):
                state = "account_halt"
            elif Q(g,cap) <= Q(3,4):
                state = "growth_halt"
            if state.endswith("_halt"):
                quarantined,g = g,0
        e.update(action=state if quarantined else "settled",debit=spent,proceeds=proceeds,
                 settled=settled,locked=core,high=high,sweep=transferred,
                 quarantine=quarantined,available=g)
        if state.endswith("_halt"):
            break
    cash = core+g+stashed+quarantined
    return dict(policy=policy,start=start,cost=cost,mode=mode,opportunities=len(tape),
                observed=j,completed=booked,denied=blocked,status=state,last_settled=settled,
                end_mark=cash+open_net,cash=cash,available_growth=g,pending_cash=stashed,
                outstanding_mark=open_net,blocked_gross=refused_gross,final_high=high,
                growth_ceiling=allocation(policy,high)[0],locked=core,quarantined=quarantined,
                spare_core=cash-core-g-quarantined-stashed,swept=core-initial_core,sweep_count=sweeps,
                max_settled_decline_pct=declined*100,
                model_cost_debits=None if mode=="allocation" else paid),events


def levels(doc):
    rows = doc["checkpoints"]
    assert len(rows)==45
    assert {(r["high"],r["policy"]) for r in rows} == set(product(
        (x*U for x in (8,12,16,32,64,100,1_000,10_000,100_000)),MODELS))
    for r in rows:
        h = r["high"]
        g,c = allocation(r["policy"],h)
        q,spent,fee = buy(g,SCALE,20,0)
        gross = q//2
        value = h-spent+gross*499//500
        possible = gross>=MINIMUM
        expected = dict(high=h,policy=r["policy"],growth=g,growth_pct=round(100*g/h,8),
                        locked=c,surplus=0,after_total_growth_loss=c,
                        full_loss_account_halt=10*c<=7*h,strict_cap=min(h//10,820_000),
                        strict_permitted=False,buy_possible=True,gap_gross=gross,
                        sale_possible=possible,entry_cost=fee,exit_cost=ceil(Q(gross,500)) if possible else None,
                        gap_mark_total=value,gap_loss_pct=round(100*(h-value)/h,8),
                        gap_cash_after_sale=value if possible else None,
                        growth_after_sale=value-c if possible else None,
                        new_buy_after_sale_possible=bool(buy(value-c,SCALE,20,0)) if possible else None)
        assert expected==r,(expected,r)
    sequence = [8,16,12,16,20,16,20,24]
    cross = []
    for key in MODELS:
        last = 0
        for j,x in enumerate(sequence):
            h = max(sequence[:j+1])*U
            _,c = allocation(key,h)
            cross.append(dict(policy=key,point=j,total=x*U,high=h,locked=c,
                              transferred=c-last,available=x*U-c))
            last = c
    assert cross==doc["repeated_settlements"]


def csv_equality(name, records):
    with (BASE/name).open(encoding="utf8",newline="") as f:
        table = csv.DictReader(f)
        for line,expected in zip(table,records,strict=True):
            assert line.keys()==expected.keys()
            for k,v in expected.items():
                if v is None:
                    assert not line[k]
                elif type(v) is int and k not in (
                        "point","observed","opportunities","completed","denied","sweep_count"):
                    assert Decimal(line[k])*U==v,(name,line[k],v)
                else:
                    assert line[k]==str(v),(name,line[k],v)


def main():
    if not __debug__:
        raise RuntimeError("Audit requires Python without optimization")
    doc = read("proof.json")
    for name,sha in doc["sources"].items():
        assert sha256((BASE/name).read_bytes()).hexdigest()==sha
    assert doc["sources"]["../core/trace.json"]=="1f513a4d20e14d3e276a0007d1f9e89758130b8745e7945be0c615d46d4edc25"
    inp = pairs()
    assert doc["pairs"]==inp
    assert doc["costs"]=={n:dict(bps=b,fixed=f,buffer=True,delay=1) for n,(b,f) in FEES.items()}
    levels(doc)
    idx = {(r["path"],r["start"],r["mode"],r["cost"],r["policy"]):r for r in doc["rows"]}
    assert len(idx)==len(doc["rows"])==2560
    traces = {}
    stats = Counter()
    for key in product(inp,STARTS,MODES,FEES,MODELS):
        path,high,mode,cost,rule = key
        expected,log = reconstruct(rule,high,inp[path],mode,cost)
        expected["path"] = path
        # The report prints a binary floating-point ratio rounded to six places.
        # Check its distance from the exact fraction, allowing either tie rule.
        shown = idx[key]["max_settled_decline_pct"]
        assert abs(Q(str(shown))-expected["max_settled_decline_pct"]) <= Q(1,2_000_000)
        expected["max_settled_decline_pct"] = shown
        assert idx[key]==expected, (key,[(k,v,idx[key][k]) for k,v in expected.items() if idx[key][k]!=v])
        if high==8*U and cost=="base" and mode!="existing_cap":
            traces["/".join((path,mode,rule))] = log
        stats[expected["status"]] += 1
    assert traces==doc["traces_8_base"]
    assert stats==doc["states"]
    csv_equality("grid.csv",doc["rows"])
    csv_equality("levels.csv",doc["checkpoints"])
    csv_equality("crossings.csv",doc["repeated_settlements"])
    csv_equality("base.csv",[r for r in doc["rows"] if r["path"]=="full" and r["cost"]=="base" and r["start"]==8*U])
    print("PASS 164 archive prices, 2560 scenarios, 120 ledgers, 45 levels, 40 crossings, 4 CSVs.")
    print("Statuses",dict(stats))


if __name__=="__main__":
    main()
