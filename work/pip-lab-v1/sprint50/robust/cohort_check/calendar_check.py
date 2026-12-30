"""Check overlap and persistence using only the independently calculated cash ledger."""
from csv import DictReader
from decimal import Decimal as D
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "restarts"


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def month(n):
    return f"{2020+n//12}-{n%12+1:02}"


def main():
    table = DATA / "Cases.csv"
    summary = DATA / "Summary.json"
    totals = json.loads(summary.read_bytes())
    assert digest(table) == totals["cases_sha256"] == "4647972f6e7f3e5da346c26d2e782ac04cddfc728a15fe67f39d0186cabc0193"
    with table.open(newline="", encoding="ascii") as f:
        raw = list(DictReader(f))
    cases = {(r["method"], int(r["months"]), r["start"], r["cost"]):r for r in raw}
    assert len(cases) == len(raw) == 560
    joint = {}
    intervals = []
    groups = {}
    repeat = {}
    for method in ["Fixed", "Hold"]:
        for n in [12, 16]:
            report, = [r for r in totals["components"] if (r["method"],r["months"]) == (method,n)]
            starts = []
            high = []
            threshold = 40000+4000*n
            for i in range(84-n):
                keys = (method,n,month(i))
                rows = [cases[keys+(cost,)] for cost in ("Base","Stress")]
                for r in rows:
                    assert r["end"] == month(i+n-1)
                    assert r["status"] == "settled" and not int(r["refused"])
                    assert int(r["sales"]) == (3 if method=="Hold" else 3*n)
                    assert (D(r["end_usd"]) >= threshold) == bool(int(r["passes"]))
                    assert r["every_month"] == "0"
                high.append(D(rows[1]["end_usd"]))
                joint[method,n,i] = all(int(r["passes"]) for r in rows)
                if joint[method,n,i]:
                    starts.append(month(i))
                    intervals.append((i,i+n-1,method))
            assert starts == report["joint_starts"]
            assert report["later_n"] == len(high[24:])
            assert len([m for m in starts if m >= "2022-01"]) == report["later_joint"]
            assert sum(v>40000 for v in high) == report["Stress"]["above_cash"]
            assert all(v!=40000 for v in high)
            best = max(high[24:])
            groups[f"{method}/{n}"] = dict(starts=len(high), hits=starts, later=len(high[24:]),
                losses_under_higher_fees=sum(v<40000 for v in high),
                after_2021_high_fee_best=format(best,".2f"), best_later_start=month(high.index(best,24)),
                after_2021_high_fee_shortfall=format(threshold-best,".2f"))
        winners_12 = {i for i in range(68) if joint[method,12,i]}
        winners_16 = {i for i in range(68) if joint[method,16,i]}
        repeat[method] = {"matched_starts":68, "pass_both":[month(i) for i in sorted(winners_12 & winners_16)],
                          "only_12":[month(i) for i in sorted(winners_12-winners_16)],
                          "only_16":[month(i) for i in sorted(winners_16-winners_12)],
                          "neither":68-len(winners_12 | winners_16)}
    first = max(a for a,_,_ in intervals)
    last = min(b for _,b,_ in intervals)
    disjoint = sum(b<c or d<a for (a,b,_),(c,d,_) in combinations(intervals,2))
    assert (first<=last) == (disjoint == 0)
    return dict(source_sha256=digest(table), summary_sha256=digest(summary),
                code_sha256=digest(Path(__file__)), plan_sha256=digest(HERE/"Plan.md"),
                records=len(raw), groups=groups, matched_horizons=repeat,
                matched_successes=len(intervals), distinct_success_intervals=len({(a,b) for a,b,_ in intervals}),
                common_calendar_months=[month(i) for i in range(first,last+1)],
                disjoint_success_pairs=disjoint, new_market_observations=0, orders=0)


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
            and sys.flags.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit("Use Python 3.12 -B -I -S")
    result = main()
    if (HERE/"Check.json").exists():
        assert result == json.loads((HERE/"Check.json").read_bytes())
    print(json.dumps(result,indent=2,sort_keys=True))
