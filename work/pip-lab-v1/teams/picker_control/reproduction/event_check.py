"""PIP-202 local consistency check with an event-only replay independent of independent.py."""
from collections import Counter
import csv
from datetime import datetime, UTC
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
from random import Random
import statistics
import sys

ROOT = Path(__file__).resolve().parent
HERE = ROOT.parent
ARCHIVE = HERE.parent / "growing_book"
PHASES = {"validation": ["2025-08", "2025-09", "2025-10", "2025-11", "2025-12", "2026-01"],
          "later": ["2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]}
FACTORS = {"standard": (0.998**2,6200), "stress": (0.995**2,12400), "lower": (0.999**2,620)}


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def need(ok, text):
    if not ok:
        raise ValueError(text)


def read_csv(file):
    with (ROOT / file).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def ym(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m")


def check_sources():
    seal = json.loads((HERE / "Freeze.json").read_bytes())
    method = json.loads((ROOT / "Methods.json").read_bytes())
    results = json.loads((ROOT / "Receipt.json").read_bytes())
    need(digest(HERE / "Freeze.json") == results["freeze"] == method["freeze"], "freeze mismatch")
    need(digest(ROOT / "independent.py") == results["method"] == method["code"], "code mismatch")
    need(seal["sha256"] == results["sha256"], "input list")
    for name, expected in seal["sha256"].items():
        need(digest(HERE / name) == expected, f"changed source {name}")
    for name, expected in results["outputs"].items():
        need(digest(ROOT / name) == expected, f"changed result {name}")
    archive = json.loads((ARCHIVE / "Calendars.json").read_bytes())
    pool = {}
    for key, cal in archive["calendars"].items():
        if not key.startswith("majors/"):
            continue
        _, phase, rid = key.split("/")
        for e in cal["events"]:
            need(e["kind"] in ("time", "stop"), "missing price, no event-only comparison")
            pool.setdefault((phase,int(rid),ym(e["decision"])),[]).append(e)
    return pool


def verify_aliases():
    sets = {(p,m):[] for p,months in PHASES.items() for m in months}
    for r in read_csv("Scores.csv"):
        if int(r["score"]) > 0:
            sets[r["phase"],r["month"]].append((int(r["score"]),int(r["role"])))
    schedules = read_csv("Schedules.csv")
    labels = {}
    for phase, months in PHASES.items():
        pools = [sorted(k for _,k in sets[phase,m]) for m in months]
        rng = Random(202)
        ex = tuple(rng.choice(p) if p else 0 for p in pools)
        winner = tuple(min(sets[phase,m], key=lambda item: (-item[0],item[1]))[1] if sets[phase,m] else 0 for m in months)
        plans = {r["label"]:tuple(int(n) for n in r["schedule"].split("-")) for r in schedules if r["phase"]==phase}
        need(plans["Monthly"] == winner and plans["Random202"] == ex, "noncausal choice")
        active = sum(bool(p) for p in pools)
        expected = {
            "Positive":set(itertools.product(*(p or [0] for p in pools))),
            "Timing":{s for s in itertools.product((0,10),repeat=6) if sum(s)==active*10},
            "Always":{(r,)*6 for r in range(1,13)},
            "Matched":{tuple(r if p else 0 for p in pools) for r in range(1,13)}
        }
        for family, full in expected.items():
            rows = [s for k,s in plans.items() if k.startswith(family)]
            need(len(rows)==len(full) and set(rows)==full, f"{family} set disagreement")
        labels[phase] = plans
    return labels


def check_account(row, pool):
    phase, sizing, cost = row["phase"], row["sizing"], row["cost"]
    seq = map(int,row["schedule"].split("-"))
    events = [e for m,r in zip(PHASES[phase],seq,strict=True) for e in pool.get((phase,r,m),())]
    factor, fees = FACTORS[cost]
    value, peak, previous = 8_000_000, 8_000_000, 0
    overlap = refusals = exposure = total_cost = stops = crosses = peak_drop = 0
    exits, names, months = [], Counter(), Counter()
    for ev in sorted(events,key=lambda x:x["decision"]):
        if ev["decision"] <= previous:
            overlap += 1
            continue
        cents = 62 if sizing=="Flat" else int(Fraction(value*31, 4_000_000))
        amount = cents * 10_000
        if cents < 42 or (amount + fees)*10 > value:
            refusals += 1
            continue
        previous = ev["observed"]
        net = int((amount * factor) * ev["ratio"]) - amount - fees
        value += net
        peak = max(peak, value)
        peak_drop = max(peak_drop,peak-value)
        exits.append(net)
        names[ev["symbol"]] += net
        months[ym(previous)] += net
        crosses += int(ym(previous)!=ym(ev["entry"]))
        stops += int(ev["kind"]=="stop")
        total_cost += int(amount * ev["ratio"]) - amount - net
        exposure += (previous - ev["entry"]) // 3600 + 1
    result = dict(final=value,net=sum(exits),sales=len(exits),fees=total_cost,exposed_hours=exposure,
                  scheduled=len(events),missed=overlap,rejected=refusals,stop_sales=stops,cross_month_sales=crosses,
                  peak=peak,drawdown=peak_drop,without_best=sum(exits)-max([0]+exits),
                  without_asset=sum(exits)-max([0]+list(names.values())),
                  without_month=sum(exits)-max([0]+list(months.values())))
    for field, expected in result.items():
        need(int(row[field]) == expected, f"{phase} {cost} {sizing} {row['schedule']} {field}")
    return len(result), len(exits)


def main():
    need(sys.version_info[:2] == (3,12) and sys.argv[1:] in (["write"],["check"]), "Python 3.12 write or check")
    events = check_sources()
    labels = verify_aliases()
    required = {(p, s, c, seq) for p, plans in labels.items() for seq in set(plans.values())
                for s in ("Growth", "Flat") for c in FACTORS}
    summary = Counter()
    net = {}
    for row in read_csv("Accounts.csv"):
        key = (row["phase"],row["sizing"],row["cost"],tuple(map(int,row["schedule"].split("-"))))
        need(key in required and key not in net,"unknown or duplicated account")
        comparisons, count = check_account(row, events)
        summary.update({"fields":comparisons,"sales_with_repetition":count,"accounts":1})
        net[key] = int(row["net"])
    need(set(net)==required, "omitted accounts")
    for row in read_csv("Distributions.csv"):
        p,s,c,family = (row[k] for k in ("phase","sizing","cost","family"))
        values = [net[p,s,c,seq] for k,seq in labels[p].items() if k.startswith(family)]
        require_mean = Fraction(sum(values),len(values))
        need(require_mean == Fraction(row["average_net"]), "mean")
        need(statistics.median(list(map(Fraction,values))) == Fraction(row["median_net"]), "median")
        for anchor, target in (("cash",0), ("monthly",net[p,s,c,labels[p]["Monthly"]]),
                               ("matched10",net[p,s,c,labels[p]["Matched10"]])):
            for k,flag in (("above_",1),("equal_",0),("below_",-1)):
                need(sum((v>target)-(v<target)==flag for v in values) == int(row[k+anchor]),"distribution")
        summary["distributions"] += 1
    summary["labeled_schedules"] = sum(len(plans) for plans in labels.values())
    summary["unique_phase_schedules"] = sum(len(set(plans.values())) for plans in labels.values())
    result = {"verification":dict(summary), "script":digest(Path(__file__).resolve()),"receipt":digest(ROOT/"Receipt.json")}
    blob = (json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    filename = ROOT / "EventCheck.json"
    if sys.argv[1] == "write":
        with filename.open("xb") as f:
            f.write(blob)
    else:
        need(filename.read_bytes()==blob, "changed output")
    print(result["verification"])


if __name__ == "__main__":
    main()
