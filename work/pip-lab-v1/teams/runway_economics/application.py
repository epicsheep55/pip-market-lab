"""PIP-283 supplemental labor-capacity test, Python 3.12, offline."""

import csv
from fractions import Fraction
from hashlib import sha256
import io
from itertools import combinations, product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent / "runways"
LOCK = HERE / "ApplicationLock.json"
UPSTREAM = ["Cases.csv", "Summary.json", "Receipt.json"]
CASE_SHA = "55a4eb6b64fa7f051901060620dbe9a303253459cc79efefdafff02969a66cfc"
CALENDAR = range(1928, 2000)
PAIR = list(combinations(range(1, 13), 2))
GOAL, RATE, PREMIUM = 400_000, 3500, 18_000_000   # cents


def packed(v):
    return (json.dumps(v, indent=2) + "\n").encode("ascii")


def encode(rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().encode("ascii")


def rank(xs):
    return sorted(xs)[(len(xs)-1)//2] if xs else None


def chronological(d, off, pay):
    available = d*12
    for m in range(1, 13):
        if m not in off:
            available += pay
        available -= GOAL
        if available < 0:
            return False
    return True


def test(d, count):
    if d is None:
        return [None]*3
    uninterrupted = chronological(d, (), 100*RATE)
    catchup = sum(chronological(d, months, 120*RATE) for months in PAIR)
    capped = sum(chronological(d, months, 100*RATE) for months in PAIR)
    assert uninterrupted == (d >= 50_000)
    assert (catchup == 66) == (d >= 66_667)
    assert (capped == 66) == (d >= 108_334)
    assert capped in (0, 66)
    assert catchup == sum((j-1) for j in range(2, 13) if d*12 >= 840_000 - 20_000*j)
    count[0] += 133
    return [int(uninterrupted), catchup, capped]


def score():
    assert sha256((BASE/"Cases.csv").read_bytes()).hexdigest() == CASE_SHA
    receipt = json.loads((BASE/"Receipt.json").read_bytes())
    observed = json.loads((BASE/"Summary.json").read_bytes())
    assert receipt["sha256"] == CASE_SHA == observed["pins"]["Cases.csv"]
    values = {}
    with (BASE/"Cases.csv").open(encoding="ascii", newline="") as f:
        for r in csv.DictReader(f):
            if (r["strategy"],r["years"],r["spend"]) != ("Balanced","15","10") or r["saving"] not in ("0","1000"):
                continue
            key = (r["cost"],r["path"],int(r["saving"]),int(r["start"]))
            assert key not in values
            assert int(r["principal"]) == 40000 + int(r["saving"])*180
            values[key] = int(r["both"]) if r["both"] else None
    assert len(values) == 8*len(CALENDAR) == 576
    groups, pairs, rows, count, comparison = [], [], [], [0], []
    for cost, path in product(("Base", "Stress"), ("observed", "replace")):
        window = {}
        for saving in (0, 1000):
            ceilings = [values[cost,path,saving,year] for year in CALENDAR]
            med = rank([c or 0 for c in ceilings])
            s = observed["grid"][f"Balanced|{cost}|{path}|15|10|{saving}"]["all"]
            assert med == s["both"]["q"][1] and s["n"] == len(CALENDAR)
            assert s["both"]["nulls"] == ceilings.count(None)
            c = [None if x is None else min(x, GOAL) for x in ceilings]
            window[saving] = c
            med = min(med, GOAL)
            group = dict(cost=cost, timing=path, saving_usd=saving, n=len(c), infeasible=c.count(None),
                         valid_zero=c.count(0), lower_middle_usable_cents=med,
                         hours_per_earning_month_12=round((GOAL-med)/RATE, 2),
                         hours_per_earning_month_10=round((GOAL-med)*12/(10*RATE), 2),
                         steady_or_catchup_annual=0, catchup_all_placements=0, lost_to_timing=0,
                         capped_all_placements=0)
            for year, d in zip(CALENDAR, c, strict=True):
                steady, catchup, cap = test(d, count)
                if d is not None:
                    group["steady_or_catchup_annual"] += steady
                    group["catchup_all_placements"] += catchup == 66
                    group["lost_to_timing"] += bool(steady and catchup < 66)
                    group["capped_all_placements"] += cap == 66
                rows.append(dict(cost=cost,timing=path,saving_usd=saving,start=year,
                                 capped_support_cents=d,floor_valid=d is not None,
                                 steady=steady,catchup_out_of_66=catchup,capped_out_of_66=cap))
            assert group["lost_to_timing"] == group["steady_or_catchup_annual"] - group["catchup_all_placements"]
            groups.append(group)
        diffs = []
        for year, a, b in zip(CALENDAR, window[0], window[1000], strict=True):
            d = None if a is None or b is None else b-a
            qualifies = None
            if d is not None:
                diffs.append(d)
                qualifies = Fraction(d*120, RATE) >= Fraction(PREMIUM, RATE)
                assert qualifies == (d >= 150000)
            comparison.append(dict(cost=cost, timing=path, start=year, no_saving_cents=a,
                                   saving_cents=b, difference_cents=d, work_hours_recovered=qualifies))
        pairs.append(dict(cost=cost,timing=path,paired=len(diffs),excluded=len(CALENDAR)-len(diffs),
                          better=sum(d>0 for d in diffs), worse=sum(d<0 for d in diffs),
                          equal=sum(d==0 for d in diffs), hours_recovered=sum(d>=150000 for d in diffs),
                          lower_middle_delta_cents=rank(diffs), largest_delta_cents=max(diffs, default=None),
                          smallest_delta_cents=min(diffs, default=None)))
    assert len(comparison) == 288 and len(rows) == 576
    result = dict(note="Conditional illustration with $35 per total hour, repeating the same work schedule each year.",
                  starts_per_group=72,valid_rows=count[0]//133, work_scenarios=count[0],
                  groups=groups,paired=pairs)
    return {"Workload.json":packed(result), "Workload.csv":encode(rows), "Matched.csv":encode(comparison)}


def main():
    assert sys.version_info[:2] == (3, 12)
    src = [HERE/"Application.md", HERE/"application.py", HERE/"Results.json"]
    lock = {f.name:sha256(f.read_bytes()).hexdigest() for f in src}
    for name in UPSTREAM:
        lock["../../runways/"+name] = sha256((BASE/name).read_bytes()).hexdigest()
    if sys.argv[1:] == ["--freeze"]:
        with LOCK.open("xb") as f:
            f.write(packed(lock))
        return
    assert sys.argv[1:] in ([], ["--record"]) and packed(lock) == LOCK.read_bytes()
    outputs = score()
    outputs["WorkloadReceipt.json"] = packed({name:sha256(b).hexdigest() for name,b in outputs.items()})
    for name,b in outputs.items():
        if sys.argv[1:] == ["--record"]:
            with (HERE/name).open("xb") as f:
                f.write(b)
        else:
            assert (HERE/name).read_bytes() == b
    print("PASS. 576 historical ceilings, 288 paired starts, 8 groups. Synthetic labor assumptions.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    main()
