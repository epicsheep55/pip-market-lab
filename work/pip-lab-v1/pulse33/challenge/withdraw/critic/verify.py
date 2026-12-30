"""A cents-only settlement audit with exact fractional price ratios."""
import csv
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import itertools
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PINS = {
    "records.py":"110b684b53cd8554a35d99c4ce2c7ef7ab551597fc4f488932105b1a53aa05cc",
    "Plan.md":"ef06d29897c136b7379744533e731df19958db4dbdb4fec6d0980edd65fce8e7",
    "../Plan.md":"0bc4645c2ebfe31886cf23e5d8ccfb2a5303d55f5cb8bd16d00708e629e25cd6",
    "../../../../multi_asset/Adjusted.csv":"09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
}
NANO = 10**9
START = 800
POLICIES = ("Pair","SPY")
COSTS = {"Base": (5,0),"Spread":(20,0),"Ticket":(20,35)}


def need(condition, note):
    if not condition:
        raise ValueError(note)


def inputs():
    for name, seal in PINS.items():
        data = (HERE/name).read_bytes()
        need(sha256(data).hexdigest()==seal,name)
    prices = {}
    first, last = {}, {}
    for record in csv.DictReader(StringIO(data.decode("ascii"))):
        day = record["Date"]
        if not "2020-01-01"<=day<="2026-06-30":
            continue
        prices[day] = {s:F(record[s]) for s in ("SPY","IWM")}
        need(min(prices[day].values())>0,"prices")
        first.setdefault(day[:7],day)
        last[day[:7]] = day
    need(len(prices)==1631 and len(first)==len(last)==78,"dates")
    sealed, main = runpy.run_path(str(HERE/"records.py"))["read"]()
    key = lambda r:(r["start"],r["policy"],r["cost"])
    summaries = {key(r):r for r in main}
    records = {}
    for r in sealed:
        start,p,c = k = key(r)
        if p not in POLICIES:
            continue
        need(k not in records and r["initial_cents"]==START and r["entry_day"]==first[start],"start")
        years = [d for m,d in last.items() if m>=start]
        need(years==[v[0] for v in r["monthly"]] and len(years)==(78 if start=="2020-01" else 30),"months")
        summary = summaries[k]
        need(r["missing"]==r["insufficient"]==r["skipped"]==0 and summary["unresolved"]==0,
             "unsupported account")
        previous = START
        movements = []
        for d, value, saved in r["monthly"]:
            need(type(value) is int and value-previous==saved,"monthly cents")
            movements.append(value-previous)
            previous = value
        need(previous==r["terminal_cents"]==100*F(summary["terminal_usd"]),"endpoint")
        need(START+sum(movements[:12])==r["first12_cents"]==100*F(summary["first12_liquidation_usd"]),
             "first year")
        need(100*F(summary["fees_usd"])==r["total_fees_cents"],"total fees")
        records[k] = r, movements
    need(len(records)==12,"account count")
    return records, prices


def ceil(n,d):
    return -(-n//d)


def prepare(row,prices,n,flat_index=None):
    """Prepare a sale in cents per 1/10,000 of the full exit quote."""
    dates = [x[0] for x in row["monthly"][:n]]
    rate, each = COSTS[row["cost"]]
    qty = row["adjusted_nanounits"]
    need(set(qty)==set(row["entry_cents"]),"holdings")
    cat = ceil(sum(qty.values())*3,10000*NANO)
    fee = cat+each*len(qty)
    free = START-sum(row["entry_cents"].values())-fee
    need(free==row["before_sale_cents"] and fee==sum(row["entry_fees_cents"].values()),"entry balance")
    terms = []
    for asset, amount in qty.items():
        entry = row["entry_day"]
        buy = prices[entry][asset]*F(10000+rate,10000)
        need((row["entry_cents"][asset]*NANO)//(100*buy)==amount,"entry units")
        exit_px = prices[dates[-1]][asset]
        if flat_index is not None:
            need(0<=flat_index<n,"removal date")
            prior = dates[flat_index-1] if flat_index else entry
            removed = dates[flat_index]
            exit_px *= prices[prior][asset]/prices[removed][asset]
        scaled = exit_px * F(amount*100*(10000-rate),NANO*10000**2)
        terms.append((scaled.numerator,scaled.denominator))
    return free, fee, terms


def liquidation(sale, bp):
    free, flat, terms = sale
    total = 0
    for a,b in terms:
        proceeds = a*(10000-bp)//b
        if proceeds<100:
            return None
        total += proceeds
    net = total-flat-ceil(total*206,10000000)
    if net<0:
        return None
    return free+net


def max_drop(sale):
    # Search every integer decline. No reliance on continuous or strictly
    # decreasing proceeds. A missing exit cannot count as a feasible payment.
    threshold = None
    first_failure = None
    for bp in range(10001):
        value = liquidation(sale,bp)
        if value is not None and value>=START:
            need(first_failure is None,"disconnected feasible range")
            threshold = bp
        elif first_failure is None:
            first_failure = bp
    need(first_failure==(0 if threshold is None else threshold+1),"neighbor")
    return threshold, liquidation(sale,first_failure)


def outcome(value, free, original=None):
    need(value is not None and value>0,"unresolved exit")
    entry_fee = min(4000,ceil(START*15,1000))
    need(free>=entry_fee,"conversion would prevent entry")
    before = value-entry_fee
    out_fee = min(4000,ceil(before*15,1000))
    converted = before-out_fee
    need(converted>0,"conversion not funded")
    erased = None if original is None or original<=START else str(F(original-value,original-START))
    return {"cash_cents":value,"cushion_cents":value-START,"erased_fraction":erased,
            "conversion_in_cents":entry_fee,"conversion_out_cents":out_fee,
            "converted_cents":converted,"converted_net_cents":converted-START,
            "required_ratio":str(F(START,converted))}


def best(moves, span):
    subset = moves[:span]
    return subset.index(max(subset))


def compare(records, prices, start, n, policy, cost):
    row, moves = records[start,policy,cost]
    path = row["monthly"][:n]
    peer = "SPY" if policy=="Pair" else "Pair"
    worst = moves.index(min(moves[:n]))
    base = prepare(row,prices,n)
    initial = liquidation(base,0)
    need(initial==path[-1][1]==START+sum(moves[:n]), "sale replay")
    drop, next_cents = max_drop(base)
    result = {"start":start,"months":n,"policy":policy,"cost":cost,
        "original":outcome(initial,base[0]), "max_drop_bp":drop,"next_cents":next_cents,
        "at_limit_cents":liquidation(base,drop) if drop is not None else None,
        "worst_month":path[worst][0][:7],"worst_change_cents":moves[worst],
        "minimum_cents":min(v for _,v,_ in path),"below_start":sum(v<START for _,v,_ in path),
        "losing_months":sum(v<0 for v in moves[:n]),"wire_shortfall_cents":
        {str(fee):max(0,START+100*fee-initial) for fee in (35,50)}}
    for name, selector in (("primary",policy),("cross",peer)):
        _, selection = records[start,selector,"Base"]
        idx = best(selection,n)
        sale = prepare(row,prices,n,idx)
        need(base[:2]==sale[:2],"entry changed")
        result[name+"_month"] = path[idx][0][:7]
        result[name+"_base_gain_cents"] = selection[idx]
        result[name] = outcome(liquidation(sale,0), sale[0], initial)
    return result


def controls():
    need(best([5,-1,5,10],3)==0 and best([5,-1,5,10],4)==3,"tie or future leak")
    # One $6 sale has one cent charged on each exit fee type. At $2.02 free
    # cash and exactly $6 in principal the account just regains its $8.
    sale = (202,1,[(600,10000)])
    need(max_drop(sale)==(0,799) and max_drop((201,1,sale[2]))==(None,799),"break-even equality")
    need(liquidation((700,0,[(99,10000)]),0) is None,"unavailable exit")
    need(outcome(800,200,800)["erased_fraction"] is None,"zero gain")
    need(outcome(825,200,810)["erased_fraction"]=="-3/2","gain sign")
    return {"tie":True,"equality":True,"missing_withheld":True,"zero_gain":True,"signed_share":True}


def verify():
    records, prices = inputs()
    cases = []
    for start, length in (("2020-01",78),("2024-01",30)):
        for n,policy,cost in itertools.product((12,length),POLICIES,COSTS):
            cases.append(compare(records,prices,start,n,policy,cost))
    need(len(cases)==24,"case count")
    return {"research_only":True, "orders":0, "signals_recomputed":False,
            "original_changes_checked":sum(len(m) for _,m in records.values()),
            "declines_checked":10001*len(cases), "controls":controls(), "cases":cases}


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
