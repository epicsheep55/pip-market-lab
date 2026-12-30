"""PIP-193. Post-score comparison, including checks of the lead's extra diagnostics.

Both original calculations were sealed and scored before this comparison. Quantity
steps, spreads, passive repricing and minimum headroom are post-score checks.
"""
from collections import Counter
import csv
from datetime import UTC, datetime
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
LAB = HERE.parents[2]
NAMES = ["Evidence.json","Costs.json"]
OUR_INPUTS = ["Before.json","Receipt.json","Calculation.json","SupplementBefore.json",
              "SupplementReceipt.json","Supplement.json","reconcile.py"]
FILES = [HERE/x for x in OUR_INPUTS] + [LEAD/k for k in NAMES]


def obj(p):
    return json.loads(p.read_bytes())


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def verify(p, expected):
    if sha(p) != expected:
        raise ValueError(p.name+" changed")


def hashes():
    for path, keys in ((LAB, obj(LEAD/"Freeze.json")["sha256"]),
                       (LEAD, obj(LEAD/"AdditionSeal.json")["sources"]),
                       (LAB, obj(HERE/"Before.json")["archived"]),
                       (HERE, obj(HERE/"Before.json")["verification"]),
                       (HERE, obj(HERE/"SupplementBefore.json")["signed"])):
        for k, v in keys.items():
            verify(path/k, v)
    for prefix, result, key in [("", "Calculation.json", "calculation"), ("Supplement", "Supplement.json","result")]:
        receipt = obj(HERE/(prefix+"Receipt.json"))
        verify(HERE/(prefix+"Before.json"), receipt["before"])
        verify(HERE/result, receipt[key])
    return {p.name:sha(p) for p in FILES}


def same(a,b,section,counter,diff):
    if type(a)!=type(b):
        diff.append(section+" type")
    elif isinstance(a,dict):
        for k in sorted(set(a) ^ set(b)):
            diff.append(section+" "+k+" missing")
        for k in sorted(set(a) & set(b)):
            same(a[k],b[k],section+"/"+k,counter,diff)
    elif isinstance(a,list):
        if len(a)!=len(b):
            diff.append(section+" length")
        for i, (x,y) in enumerate(zip(a,b)):
            same(x,y,section+"/"+str(i),counter,diff)
    else:
        counter[section.split("/")[0]]+=1
        if a!=b:
            diff.append(section)


def order_book(snapshot,number):
    data = obj(LAB/f"field/{number}.json")
    items = {}
    for s,floor in snapshot["levels"].items():
        bid,ask,bsize,asize = map(D,data["ticks"][s][1:])
        mid = (ask + bid) / 2
        spread = dict(buy_vs_mid_bp=f"{10000*(1-mid/ask):.6f}",
                      sell_vs_mid_bp=f"{10000*(1-bid/mid):.6f}", full_bp=f"{10000*(ask-bid)/mid:.6f}",
                      display_covers_ticket=min(bid*bsize,ask*asize)>=D(".62"))
        items[s] = dict(minimum=floor, spread=spread)
    return dict(date_utc=snapshot["time"][:19].replace("T"," "), items=items)


def thresholds():
    hurdle = F(620621,620000)*F(1000,999)**2 - 1
    move = lambda rate: int(620000*F(999,1000)**2*(1+F(rate,10000))) - 620620
    return dict(flat=move(0), at_30bp=move(30), at_31bp=move(31), fraction=str(hurdle),
                percent=f"{100*D(hurdle.numerator)/hurdle.denominator:.8f}")


def listed_rules(levels):
    full = {}
    for v in obj(LAB/"three_places/Reference.json")["market"]:
        if v["symbol"] in levels:
            floor = v["notional"][0]
            size, = [x for x in v["size"] if x["filterType"]=="LOT_SIZE"]
            full[v["symbol"]] = dict(minimum=levels[v["symbol"]], average_minutes=floor["avgPriceMins"],
                                      date_utc=v["asof"], market=floor["applyMinToMarket"],
                                      minimum_quantity=size["minQty"], step=size["stepSize"])
    return full


def asset_values(s, stats, rows, rules):
    n = stats["n"]
    stops = stats["stops"]
    flat = sum(r["symbol"]==s and int(r["base_10"])==620 for r in rows)
    match = dict(starts=n, lower_net=stats["net"], wins=stats["wins"], flat=flat,
                 losses=n-stats["wins"]-flat, time=n-stops)
    if stops:
        match["stop"] = stops
    if s in rules:
        filt = rules[s]
        trades = [r for r in rows if r["symbol"]==s]
        sizes = [F(61938,100000)/F(str(float.fromhex(r["entry_hex"]))) for r in trades]
        match.update(full_filter_count=len(sizes),
            below_minimum_quantity=sum(q<F(filt["minimum_quantity"]) for q in sizes),
            exact_model_lot_step=sum(q%F(filt["step"])==0 for q in sizes),
            under_full_entry=sum(620000<filt["minimum"] for _ in trades),
            under_full_sale=sum(619380*float.fromhex(r["ratio_hex"])<filt["minimum"] for r in trades))
    return match


def ceil_cost(mark,count):
    val = F(mark)*count/1000
    return -(-val.numerator//val.denominator)


def recheck():
    baseline = obj(HERE/"Calculation.json")
    extra = obj(HERE/"Supplement.json")
    symbols = sorted(baseline["sales_by_asset"])
    phases = baseline["windows"]
    levels = baseline["observations"]
    rules = listed_rules(levels[2]["levels"])
    fixed = dict(unchanged=min(x["lower_caps"]["joint_cap"] for x in phases.values()),
                 omit_one_best_per_period=min(x["remove_best_caps"]["joint_cap"] for x in phases.values()))
    network = {str(c):dict(fixed_at_60=ceil_cost("60",c),sol_limit=f"{D(310000)/c:.9f}")
               for c in (5000,21000,50000)}
    expected = dict(seal=sha(LEAD/"Freeze.json"),pairs=symbols,periods={},fixed_room=fixed,
                    units="microdollars except quoted decimal dollar ranges and bps",
                    field=[order_book(x,i) for i,x in enumerate(levels[:2])],
                    full_filters=rules,network_examples=network)
    alt = dict(seal=sha(LEAD/"AdditionSeal.json"),threshold=thresholds(),periods={},sale_minima={},
               units="microdollars except sale_usd, minimum_usd_12_places and indicated ratios")
    with (LAB/"teams/price_room/Sales.csv").open(encoding="utf-8-sig",newline="") as f:
        ledger = [r for r in csv.DictReader(f) if r["key"] in ["majors|11|"+k for k in phases]]
    meta = obj(LAB/"inputs/majors.json")
    tape = (LAB/"inputs/majors.bin").read_bytes()
    def spot(t):
        loc = (int(t)-meta["start"])//3600+meta["symbols"].index("SOLUSDT")*meta["hours"]
        return D(str(struct.unpack_from("<d",tape,loc*56)[0]))
    def stamp(ym):
        return int(datetime.fromisoformat(ym+"-01").replace(tzinfo=UTC).timestamp())

    for sym, data in extra["pooled_scale_only"].items():
        gross, period = min((D(".61938")*D.from_float(float.fromhex(r["ratio_hex"])),
                             r["key"].split("|")[-1]) for r in ledger if r["symbol"]==sym)
        alt["sale_minima"][sym] = dict(minimum_usd_12_places=f"{gross:.12f}",period=period,
                                       sale_usd=data["minimum"],sales=data["n"])
    for phase, book in phases.items():
        rows = [r for r in ledger if r["key"]=="majors|11|"+phase]
        audit = book["checks"]
        months = book["lower_by_month"]
        seq = extra["phases"][phase]["lamports_per_leg"]
        results = book["series"]
        lower = results["lower"]
        dates = book["dates_utc_inclusive_exclusive"]
        prices = {k:[spot(r[k]) for r in rows] for k in ("entry","sale")}
        ratios = [D.from_float(float.fromhex(r["ratio_hex"])) for r in rows]
        def display(factor):
            return [format(D(factor)*choice(ratios),".9f") for choice in (min,max)]
        compare = {}
        for i in range(2):
            values = book["below_references"][f"field/{i}.json"]
            for key, raw in [("entry","entry"),("sale","sale_after_entry_haircut"),("no_fee_sale","gross_sale")]:
                compare[f"start_{i}_{key}_below"] = values[raw]["below"]
        keys = "best credits debits fixed_total flat funded_cash losses net proportional_total sol trim_net wins".split()
        charges = {case:{k:results[case][k] for k in keys} for case in ("lower","standard")}
        assets = {s:asset_values(s,v,rows,rules) for s,v in book["lower_by_symbol"]["groups"].items()}
        expected["periods"][phase] = dict(period=dates, assets=assets, cases=charges, starts=len(rows),
            timed=audit["time"], stops=audit.get("stop",0), window_end=audit.get("window_end",0),
            status="COMPLETE", attempted_missing=book["missing"], unresolved=book["missing"],
            overlaps_skipped=audit["overlap"], before_charges=results["free"]["net"],
            minimum_comparison=compare, range_before_sale_cost=display(".61938"),
            range_with_no_charges=display(".62"), positive_months=months["profitable"],
            months={k:v["net"] for k,v in months["groups"].items()},
            missing_proxy_marks={k:sum(int(z<=0) for z in v) for k,v in prices.items()},
            proxy_SOL_price={k:[str(min(v)),str(max(v))] for k,v in prices.items()},
            proxy_fee_counts={c:dict(entry_over=v["buy_over_310"],sale_over=v["sale_over_310"]) for c,v in seq.items()})
        contribution = sum(assets[s]["lower_net"] for s in ("TAOUSDT","ZECUSDT"))
        scenarios = {}
        for label, info in seq.items():
            count = int(label)
            passive_fees = ceil_cost(spot(stamp(dates[0])+3600),count)+ceil_cost(spot(stamp(dates[1])-3600),count)
            cash, margins = 8000000, []
            for r in rows:
                b = ceil_cost(spot(r["entry"]),count)
                margins.append(min(cash//10,820000)-620000-2*b)
                cash += int(r["base_10"])-b-ceil_cost(spot(r["sale"]),count)
            if cash!=info["funded_end"] or min(margins)<0:
                raise ValueError("recheck funding")
            scenarios[label] = dict(best=info["arithmetic_net"]-info["arithmetic_without_best"],
                first_block=info["funding_failure"], fixed_total=info["costs"],funded_cash=info["funded_end"],
                less_best=info["arithmetic_without_best"],minimum_funded_headroom=min(margins),
                net=info["arithmetic_net"],passive=lower["sol"]+620-passive_fees,positive=info["wins"],
                total_entry=info["buy_costs"],total_sale=info["sale_costs"])
        alt["periods"][phase] = dict(TAO_ZEC=contribution,remaining_five=lower["net"]-contribution,scenarios=scenarios)
    detail = dict(distinct_hours=len({r[k] for r in ledger for k in ("entry","sale")}),
                  n=len(ledger), full_lot_checks=0, below_minimum_quantity=0, exact_steps=0,
                  market_pairs=len(rules), covered_depth=0, worst_leg_bp="0")
    for window in expected["periods"].values():
        for entry in window["assets"].values():
            detail["full_lot_checks"] += entry.get("full_filter_count",0)
            detail["below_minimum_quantity"] += entry.get("below_minimum_quantity",0)
            detail["exact_steps"] += entry.get("exact_model_lot_step",0)
    for snap in expected["field"]:
        for asset in snap["items"].values():
            detail["covered_depth"] += int(asset["spread"]["display_covers_ticket"])
            detail["worst_leg_bp"] = max(detail["worst_leg_bp"],asset["spread"]["buy_vs_mid_bp"],
                                         asset["spread"]["sell_vs_mid_bp"],key=D)
    return expected, alt, detail


if __name__=="__main__":
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise ValueError("Use Python 3.12 -B -I -S")
    inputs = hashes()
    primary, supplemental, totals = recheck()
    diffs, checks = [], Counter()
    for filename, candidate in zip(NAMES,[primary,supplemental], strict=True):
        same(candidate,obj(LEAD/filename),filename,checks,diffs)
    if hashes()!=inputs:
        raise ValueError("changed input")
    print(checks, totals, diffs[:15])
    result = dict(sha256=inputs, differences=diffs, fields_compared=checks, supplemental_checks=totals)
    p = HERE / ("Comparison.json" if not diffs else "Difference.json")
    b = (json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
    if not p.exists():
        with p.open("xb") as f:
            f.write(b)
    if p.read_bytes()!=b or diffs:
        raise ValueError("check differences")
