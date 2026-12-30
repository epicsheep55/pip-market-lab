"""Reconcile the additional omission tests and summaries, then count cumulative target crossings."""
import json
import math
import sys
import statistics
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import HOME, check, sha, output
from challenge import lock
from match import rows, indexed, PRIMARY

MONEY = set("cash baseline net fees spent received opening closing daily_min daily_max turnover first_cash second_cash "
            "carried_from carried_to carried_gain carried_mean fresh_cash first min max median target worst best gain average".split())
RATIOS = {"drawdown", "max_weight"}
PEAK = dict(money=0., fraction=0.)


def seals():
    check(sha(HOME/"Challenge.json") == "097c60248dd1702588559e9a17f302b665e58406e18bab4cc80d943f36b31d29"
          and sha(PRIMARY/"Derived.json") == "8572af79477d7c35dc17c3d50e80fe1ff2666fb8fec2701167955c5f27801b0d", "receipts")
    for folder, file, seal, field in ((HOME, "Challenge.json", HOME/"ChallengeSeal.json", "files"),
                                       (PRIMARY, "Derived.json", HOME.parent/"ChallengeSeal.json", "csv_sha256")):
        record = json.loads((folder/file).read_bytes())
        check(record["seal"] == sha(seal), "seal")
        for name, digest in record[field].items():
            check(sha(folder/(name+".csv")) == digest, name)
        files = json.loads(seal.read_bytes())["files"]
        if folder == HOME:
            check(files == lock(), "review")
        else:
            check(all(sha(HOME.parent/k) == v for k, v in files.items()), "lead")


def compare(table, data, key):
    expected = indexed(rows(PRIMARY, table), key)
    local = indexed(data, key)
    check(expected.keys() == local.keys(), "key mismatch in " + table)
    for k, own in local.items():
        for field, value in own.items():
            actual = expected[k][field]
            if field in MONEY | RATIOS:
                discrepancy = abs(float(value)-float(actual))
                check(discrepancy < (1.e-8 if field in RATIOS else 1.e-5), (table, k, field, discrepancy))
                category = "fraction" if field in RATIOS else "money"
                PEAK[category] = max(PEAK[category], discrepancy)
            else:
                check(str(value) == actual, (table, k, field, value, actual))
    return len(local)


def summaries():
    raw = indexed(rows(HOME, "Accounts"), "strategy cost start months")
    cash = {(key,cost,start,int(n)):float(r["cash"]) for (key,cost,start,n),r in raw.items()}
    all_months = list(rows(HOME, "Months"))
    leaders = {r["year"]:r["top"] for r in rows(HOME, "Signals") if r["group"] == "all"}
    paired, spans, years, rolling, pace = [], [], [], [], []
    for key,cost in sorted({(k,c) for k,c,_,_ in cash}):
        tag = dict(strategy=key, cost=cost)
        logs = [r for r in all_months if r["strategy"]==key and r["cost"]==cost]
        passing = [float(r["closing"]) >= 40000+4000*i for i,r in enumerate(logs,1)]
        dates = [r["month"] for r in logs]
        above = [d for d,p in zip(dates,passing) if p]
        below = [d for d,p in zip(dates,passing) if not p]
        pace.append(dict(**tag, first_month_at_average=above[0] if above else "", months_at_average=len(above),
                         last_month_short=below[-1] if below else "", months_short=len(below),
                         resets_below=sum(a and not b for a,b in zip(passing,passing[1:])),
                         months_above_first_120=sum(passing[:120])))
        for d in dates[:103]:
            later = str(int(d[:4])+1)+d[4:]
            one, two = (cash[key,cost,start,12] for start in (d,later))
            paired.append(dict(**tag, start=d, second=later, first_cash=one, second_cash=two,
                               hit_first=int(one>=88000),hit_second=int(two>=88000),hit_both=int(min(one,two)>=88000)))
        for year in leaders:
            period = [r for r in logs if r["month"][:4] == year]
            opening = float(period[0]["opening"])
            close = float(period[-1]["closing"])
            n = len(period)
            years.append(dict(**tag, start=year+"-01", months=str(n),
                              picks=leaders[year] if key in {"drift","resize"} else "",
                              fresh_cash=cash[key,cost,year+"-01",n], carried_from=opening, carried_to=close,
                              carried_gain=close-opening, carried_mean=(close-opening)/n))
        for span, series in {"first12":logs[:12], "first16":logs[:16], "next114":logs[12:], "next12":logs[12:24],
                             "early":logs[:60], "later":logs[60:], "tenYears":logs[:120],
                             "final6":logs[120:], "all":logs}.items():
            net = [float(r["net"]) for r in series]
            opening, closing = float(series[0]["opening"]), float(series[-1]["closing"])
            spans.append(dict(**tag, span=span, start=series[0]["month"], end=series[-1]["month"], months=len(series),
                              opening=opening, closing=closing, gain=closing-opening, average=(closing-opening)/len(net),
                              losses=sum(x<0 for x in net), hits=sum(x>=4000 for x in net), worst=min(net), best=max(net),
                              worst_month=series[net.index(min(net))]["month"], best_month=series[net.index(max(net))]["month"]))
        for length in (12, 16):
            for sample, starts in {"all":dates[:127-length], "january":dates[:127-length:12],
                                   "early":dates[:61-length], "later":dates[60:127-length]}.items():
                amounts = {d:cash[key,cost,d,length] for d in starts}
                threshold = 40000+length*4000
                rolling.append(dict(**tag, sample=sample, months=str(length), starts=len(amounts), target=threshold,
                                    first=amounts[starts[0]], min=min(amounts.values()), median=statistics.median(amounts.values()),
                                    max=max(amounts.values()), min_start=min(amounts,key=amounts.get), max_start=max(amounts,key=amounts.get),
                                    hits=sum(x>=threshold for x in amounts.values()), losses=sum(x<40000 for x in amounts.values()),
                                    above_broad=sum(x>cash["broad",cost,d,length] for d,x in amounts.items()),
                                    above_qqq=sum(x>cash["qqq",cost,d,length] for d,x in amounts.items())))
    return dict(Pairs=compare("Pairs",paired,"strategy cost start"),
                Years=compare("Years",years,"strategy cost start"),
                Rolling=compare("Rolling",rolling,"strategy cost months sample"),
                Spans=compare("Spans",spans,"strategy cost span")), pace


def main():
    seals()
    focus = (dict(r, removed=("all:" if r["months"]=="126" else "")+r["removed"])
             for r in rows(HOME, "Challenge"))
    lots = "strategy cost ticker entered exited"
    reviewed = dict(Challenge=compare("Challenge", focus, "strategy cost start months removed"),
                    ChallengeMonths=compare("ChallengeMonths", rows(HOME,"FocusMonths"), "strategy cost start month"),
                    ChallengeLots=compare("ChallengeLots", rows(HOME,"FocusHoldings"), "start "+lots),
                    Holdings=compare("Holdings", rows(HOME,"AllHoldings"), lots))
    other, pace = summaries()
    reviewed.update(other)
    receipt = dict(checked=reviewed, max_absolute_differences=PEAK, mismatches=0, code=sha(HOME/"confirm.py"),
                   lead=sha(PRIMARY/"Derived.json"), independent=sha(HOME/"Challenge.json"),
                   diagnostic=output("Pace.csv", pace))
    print(receipt, output("Confirmed.json", receipt))


if __name__ == "__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12),
          "requires Python 3.12 -B -I -S")
    main()
