"""Post-score diagnostics of transfer timing and prior controls. No policy or rule changes."""
from collections import defaultdict
import csv
from decimal import Decimal as D, ROUND_DOWN
import json
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from ledger import Journal, Market, require, scenarios, RATES, ORIGINAL
from audit import SEAL, FIRST, digest, freeze, persist


def load():
    old = HERE.parents[1] / "one_portfolio" / "independent"
    data = defaultdict(list)
    hashes = {}
    for folder, receipt in [("", "results"), ("rolling", "outputs")]:
        r = old / folder / "Receipt.json"
        s = old / folder / "Months.csv"
        expected = json.loads(r.read_text(encoding="utf-8"))
        require(not expected["errors"] and expected[receipt]["Months.csv"] == digest(s), "old source")
        hashes[s.relative_to(old).as_posix()] = digest(s)
        with s.open(encoding="utf-8",newline="") as stream:
            for row in csv.DictReader(stream):
                span = row["span"]
                if not folder and span not in ("Early","Late","Long"):
                    continue
                if row["mode"] != "Keep" or row["policy"] not in ("Index","Mix"):
                    continue
                require(D(row["paid"]) == 0 and D(row["refused"]) == 0, "different control")
                data[(span,row["policy"],row["cost"])].append(row)
    require(len(data)==280 and sum(len(v) for v in data.values())==3840, "coverage")
    return data, hashes


def spy_standard(market, period, cost):
    rate,_ = RATES[cost]
    start = market.session[market.us[period[0]][0]]
    end = market.session[market.us[period[-1]][-1]]
    units = ((ORIGINAL-1)/(start*(1+rate))).quantize(D(".00000001"),rounding=ROUND_DOWN)
    return ORIGINAL - units*start*(1+rate)-1 + units*end*(1-rate)-1


def main():
    freeze()
    first = json.loads(FIRST.read_text(encoding="utf-8"))
    market = Market()
    older, hashes = load()
    totals, series, diagnostics = {},{},{}
    for key, period in scenarios(market):
        span, policy, cost = key
        if policy not in ("Split","Keep"):
            continue
        j = Journal(key, market)
        result, rows = j.run(period)
        totals[key] = result
        series[key] = rows
        if policy != "Split":
            continue
        for old in ("Mix","Index"):
            reference = older[(span,old,cost)]
            require([r["month"] for r in reference] == period, "date alignment")
            ending = ORIGINAL+sum(D(r["change"]) for r in reference)
            require(ending == D(reference[-1]["economic"]) == D(reference[-1]["cash"]), "cash reconciliation")
            require(D(reference[-1]["open_cost"]) == 0, "open terminal position")
            if old == "Index":
                require(ending == spy_standard(market,period,cost), "passive control differs")
            totals[(span,old,cost)] = dict(economic=ending)
        kept = totals[(span,"Keep",cost)]
        first_sweep = j.transfers[0][0] if j.transfers else ""
        preempted = not first_sweep or kept["trough"] < first_sweep
        if preempted:
            require(result["drawdown"] >= kept["drawdown"], "earlier trough removed retroactively")
        for row, base in zip(rows,series[(span,"Keep",cost)],strict=True):
            if row["swept"] == 0:
                require(row == base, "changed a balance before first transfer")
        diagnostics[(span,cost)] = dict(first_sweep=first_sweep,keep_trough=kept["trough"],
            could_not_improve=preempted,smaller_loss=result["drawdown"]<kept["drawdown"],
            delta={p:result["economic"]-totals[(span,p,cost)]["economic"] for p in ["Keep","Mix","Index"]},
            ending={p:totals[(span,p,cost)]["economic"] for p in ["Keep","Split","Mix","Index"]})
        if not span[0].isdigit():
            require(result["economic"] == D(first["studies"][span+"/Split/"+cost]["economic"]), "mismatch")
    fresh = {}
    for cost in RATES:
        items = [d for (s,c),d in diagnostics.items() if c==cost and s[0].isdigit()]
        fresh[cost] = dict(n=len(items),no_sweep=sum(not d["first_sweep"] for d in items),
            before_sweep_or_no_sweep=sum(d["could_not_improve"] for d in items),
            earlier_and_underwater=sum(bool(d["first_sweep"]) and d["could_not_improve"] for d in items),
            dd_better=sum(d["smaller_loss"] for d in items),
            wins={p:sum(d["delta"][p]>0 for d in items) for p in ["Keep","Mix","Index"]},
            ties={p:sum(d["delta"][p]==0 for d in items) for p in ["Keep","Mix","Index"]})
    report = dict(method="Supplement after score. Same hypotheses, prices, times and costs.",
                  source=hashes,independent=digest(FIRST),code=digest(Path(__file__)),prior_controls=280,
                  months=3840,passive_recomputed=140,fresh=fresh,
                  periods={s+"/"+c:d for (s,c),d in diagnostics.items() if not s[0].isdigit()})
    persist(HERE/"Contrasts.json",report)
    print(fresh)


if __name__ == "__main__":
    main()
