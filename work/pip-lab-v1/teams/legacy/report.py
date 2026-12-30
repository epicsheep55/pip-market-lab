"""Create exact microdollar tables and report summaries from the audited monthly ledgers."""
from collections import Counter
from statistics import median
import json

import legacy as ll
from legacy import OUT, HERE, rules, tape, check, store, csv_bytes, digest, SYMS

D = 1_000_000
GROUPS = ["all","none","1-3","4+","any_trade","earlier","later","up","down","flat"]


def usd(amount):
    return round(amount / D, 9)


def mean(values):
    values = list(values)
    return usd(sum(values)/len(values)) if values else None


def subset(rows, subgroup):
    if subgroup == "all":
        return rows
    if subgroup == "any_trade":
        return [r for r in rows if r["n"]]
    return [r for r in rows if subgroup in (r["activity"],r["phase"],r["regime"])]


def describe(rows):
    count = len(rows)
    valid = [r for r in rows if r["unresolved"] is None and r["net"] is not None]
    # Refuse to report a mean over the remaining months after a valuation failure.
    usable = valid if len(valid) == count else []
    pnls = [r["net"] for r in usable]
    gains = sum(max(0,x) for x in pnls)
    best = max(usable, key=lambda r:r["net"], default=None)
    other = [r for r in usable if r is not best]
    audit = Counter()
    for r in rows:
        audit.update(r["audit"])
    return dict(months=count, unresolved=count-len(valid), reviews=audit["reviews"],
        signals=audit["signals"], overlap=audit["overlap"], window_end=audit["window_end"],
        too_small=audit["too_small"], no_entry=audit["no_entry"], stops=audit["stop"],
        time_exits=audit["time"], closed=sum(r["n"] for r in rows),
        gross_win_trades=sum(r["gross_wins"] for r in rows), net_win_trades=sum(r["wins"] for r in rows),
        active_months=sum(r["n"]>0 for r in rows), active_4plus=sum(r["n"]>=4 for r in rows),
        no_trades=sum(not r["n"] for r in rows), low_activity=sum(0<r["n"]<4 for r in rows),
        positive=sum(x>0 for x in pnls), zero=sum(x==0 for x in pnls), negative=sum(x<0 for x in pnls),
        beat_btc=sum(r["net"]>r["hold_btc"] for r in usable),
        gross_positive=sum(r["gross_closed"]>0 for r in usable),
        mean_gross_usd=mean(r["gross_closed"] for r in usable),
        mean_fixed_usd=mean(r["fixed_cost"] for r in usable),
        mean_variable_usd=mean(r["variable_cost"] for r in usable),
        mean_cost_usd=mean(r["exact_cost"] for r in usable),
        total_cost_usd=usd(sum(r["exact_cost"] for r in rows)),
        mean_net_usd=mean(pnls), median_net_usd=usd(median(pnls)) if pnls else None,
        mean_btc_usd=mean(r["hold_btc"] for r in usable),
        mean_vs_btc_usd=mean(r["net"]-r["hold_btc"] for r in usable),
        mean_vs_cash_usd=mean(pnls),
        worst_draw_usd=usd(max(r["draw"] for r in usable)) if usable else None,
        worst_usd=usd(min(pnls)) if pnls else None,
        best_month=best["start"] if best else None, best_usd=usd(best["net"]) if best else None,
        best_share_of_positive_pct=round(100*best["net"]/gains,3) if gains else None,
        mean_without_best_usd=mean(r["net"] for r in other),
        vs_btc_without_best_usd=mean(r["net"]-r["hold_btc"] for r in other))


def attribution(rows):
    info = []
    for symbol in SYMS:
        trades = [(t,g) for r in rows for t,g in zip(r["trades"],r["gross_ledger"]) if t[1]==symbol]
        n = sum(r["n"] for r in rows)
        info.append(dict(symbol=symbol, closed=len(trades), share_pct=round(len(trades)*100/n,3) if n else None,
            net_win_trades=sum(t[7]>0 for t,g in trades), gross_micro=sum(g for t,g in trades),
            cost_micro=sum(g-t[7] for t,g in trades), net_micro=sum(t[7] for t,g in trades),
            mean_month_contribution_usd=mean(sum(t[7] for t in r["trades"] if t[1]==symbol) for r in rows)))
    return info


def main():
    receipt = json.loads((OUT/"receipt.json").read_bytes())
    check(receipt["code"] == digest(HERE/"legacy.py"), "runner mismatch")
    for name,h in receipt["outputs"].items():
        check(h == digest(OUT/name), "changed result "+name)
    ledger = []
    for name in ("monthly.jsonl","lag2.jsonl"):
        with (OUT/name).open("rb") as f:
            ledger.extend(json.loads(line) for line in f)
    check(len(ledger)==728 and len({(r["start"],r["scenario"],r["id"],r["mood_lag_days"]) for r in ledger})==728,
          "population")
    score, groups, assets, passive, panel = [], [], [], [], []
    for r in ledger:
        check(r["closed_net"] + r["exact_cost"] == r["gross_closed"], "ledger arithmetic")
        panel.append(dict(month=r["start"],phase=r["phase"],regime=r["regime"],scenario=r["scenario"],
            arm=r["id"],label=rules.LABELS[r["id"]-1],lag=r["mood_lag_days"],activity=r["activity"],
            signals=r["audit"].get("signals",0),closed=r["n"],gross_wins=r["gross_wins"],net_wins=r["wins"],
            stops=r["audit"].get("stop",0),gross_micro=r["gross_closed"],fixed_micro=r["fixed_cost"],
            variable_micro=r["variable_cost"],net_micro=r["net"],btc_micro=r["hold_btc"],cash_micro=0,
            settlement_draw_micro=r["draw"],unresolved=r["unresolved"] is not None))
    for scenario,bp,fee in ll.CASES:
        bench = [r for r in ledger if r["id"]==1 and r["scenario"]==scenario]
        for group in ("all","earlier","later","up","down","flat"):
            q = subset(bench,group)
            best = max(q,key=lambda r:r["hold_btc"],default=None)
            passive.append(dict(scenario=scenario,group=group,months=len(q),positive=sum(r["hold_btc"]>0 for r in q),
                mean_gross_usd=mean(r["hold_btc_gross"] for r in q),
                mean_cost_usd=mean(r["hold_btc_gross"]-r["hold_btc"] for r in q),
                mean_btc_usd=mean(r["hold_btc"] for r in q), mean_cash_usd=0,
                median_btc_usd=usd(median(r["hold_btc"] for r in q)) if q else None,
                best_month=best["start"] if best else None,
                mean_btc_without_best_usd=mean(r["hold_btc"] for r in q if r is not best)))
        for arm,lag in [(arm,1) for arm in range(1,13)]+[(8,2)]:
            rows = [r for r in ledger if r["id"]==arm and r["scenario"]==scenario and r["mood_lag_days"]==lag]
            check(len(rows)==28 and [(r["start"],r["hold_btc"]) for r in rows]==
                  [(r["start"],r["hold_btc"]) for r in bench], "benchmark parity")
            key = dict(scenario=scenario,arm=arm,label=rules.LABELS[arm-1],lag=lag)
            for group in GROUPS:
                groups.append(dict(**key,group=group,**describe(subset(rows,group))))
            parts = attribution(rows)
            assets += [dict(**key,**v) for v in parts]
            biggest = max(parts,key=lambda p:p["closed"])
            score.append(dict(**key,**describe(rows),leading_asset=biggest["symbol"],leading_share_pct=biggest["share_pct"]))
    all_tables = {"summary.csv":score,"subgroups.csv":groups,"assets.csv":assets,"benchmarks.csv":passive,
                  "panel.csv":panel}
    hashes = {name:store(name,csv_bytes(data)) for name,data in all_tables.items()}
    report = dict(inputs=digest(OUT/"receipt.json"), reporter=digest(HERE/"report.py"), outputs=hashes,
        summary=score, benchmarks=passive,eligible=28,required=36,can_qualify=False,continuous=False)
    print("Summary",store("summary.json",tape.canon(report)))


if __name__=="__main__":
    main()
