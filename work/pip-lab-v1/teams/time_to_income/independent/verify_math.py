"""PIP-255 numerical critic. No external dependencies or lead code."""
from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D, getcontext
from fractions import Fraction as F
from pathlib import Path
import sys

if sys.version_info[:2] != (3, 12) or not __debug__:
    raise SystemExit("Python 3.12 with assertions required")

getcontext().prec = 75
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SOURCES = [LAB / f for f in ("multi_asset/results/Months.csv", "multi_asset/results/Starts.csv",
                             "teams/compound_pay/Months.csv")]
P, W = 40_000, 4_000
UNIT = 10**24
TOL = D("0.000001")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def least_integer(predicate, lower, upper):
    assert not predicate(lower) and predicate(upper)
    while upper - lower > 1:
        mid = (lower + upper) // 2
        if predicate(mid):
            upper = mid
        else:
            lower = mid
    assert predicate(upper) and not predicate(upper - 1)
    return upper


def d(f):
    return D(f.numerator) / f.denominator


def amount(x):
    return str((d(x) if isinstance(x, F) else D(x)).quantize(D("0.01")))


def pct(x):
    return str((D(x) * 100).quantize(D("0.000000000001")))


def rates():
    """Annual factors are rationals. Bound the monthly root with adjacent integers."""
    for a in [F(100 + rate, 100) for rate in (-10, 0, 4, 5, 8, 10, 12, 15, 20, 30, 50, 120)] + [F(11, 10)**12]:
        q = least_integer(lambda k: k**12 * a.denominator >= UNIT**12 * a.numerator, 0, 2*UNIT)
        exact = q**12 * a.denominator == UNIT**12 * a.numerator
        lo, hi = D(q - int(not exact)) / UNIT, D(q) / UNIT
        row = dict(annual_pct=pct(d(a) - 1), monthly_pct=pct(hi - 1),
                   annual_principal=None, monthly_principal=None, single=None, trailing=None, inception=None)
        if a > 1:
            row["annual_principal"] = amount(12*W / (a-1))
            row["monthly_principal"] = amount(W / (hi-1))
            assert row["monthly_principal"] == amount(W / (lo-1))
            # Compare the month immediately before crossing with the upper bound too.
            row["single"] = least_integer(lambda n: lo**(n-1)*(lo-1)*P >= W, 0, 4096)
            m = row["single"]
            assert m == 1 or hi**(m-2)*(hi-1)*P < W
            # Raising both sides to the 12th eliminates the unknown monthly root.
            row["trailing"] = least_integer(
                lambda n: n >= 12 and a**(n-12)*(P*(a-1))**12 >= (12*W)**12, 11, 4096)
            row["inception"] = least_integer(
                lambda n: n > 0 and a**n * P**12 >= (P+n*W)**12, 0, 4096)
        yield row


def hurdles(n):
    # On the monthly grid k / UNIT, all three endpoint comparisons are exact.
    compare = {
        "single_pct": lambda k: P * k**(n-1)*(k-UNIT) >= W * UNIT**n,
        "trailing_pct": lambda k: P * k**(n-12)*(k**12 - UNIT**12) >= 12*W * UNIT**n,
        "inception_pct": lambda k: P * k**n >= (P+n*W) * UNIT**n,
    }
    out = {"month": n}
    for name, predicate in compare.items():
        root = least_integer(predicate, UNIT, 2*UNIT)
        out[name] = pct((D(root) / UNIT)**12 - 1)
        assert out[name] == pct((D(root-1) / UNIT)**12 - 1)
    return out


def paths():
    changes = [F(98,100)]*12 + [F(1035,1000)]*12 + [F(101,100)]*24
    results = {}
    for name, factors in (("losses_first", changes), ("losses_last", changes[::-1])):
        original = F(160_000)
        growth, present_value, balance, paid = F(1), F(0), original, F(0)
        full, missed, covered, negative = 0, [], 0, 0
        snapshots = []
        for i, f in enumerate(factors, 1):
            growth *= f
            # Each month-end draw discounted back to time zero.
            present_value += W / growth
            gain = balance * (f-1)
            covered += gain >= W
            negative += gain < 0
            draw = min(balance + gain, W)
            balance = balance + gain - draw
            assert balance == max(0, (original - present_value)*growth)
            paid += draw
            full += draw == W
            if draw < W:
                missed.append([i, amount(draw)])
            if i % 12 == 0:
                snapshots.append(amount(balance))
        results[name] = dict(unspent=amount(original*growth), paid=amount(paid), ending=amount(balance),
                             over_48_months_gain=amount(balance + paid - original), full=full,
                             first_short=missed[0] if missed else None, covered=covered, negative=negative,
                             shortfall=amount(len(changes)*W-paid), year_ends=snapshots)
    assert results["losses_first"]["unspent"] == results["losses_last"]["unspent"]
    return results


def date(i):
    return f"{2016 + i//12:04}-{i%12+1:02}"


def history():
    out = {}
    for index, file in enumerate(SOURCES):
        with file.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == [12096, 9660, 10368][index]
        groups = defaultdict(list)
        for r in rows:
            groups[r["strategy"], r["cost"], r["mode"], r.get("start", "2016-01") if index != 1 else "fresh"].append(r)
        assert len(groups) == [96, 84, 108][index]
        if index == 1:
            for group in groups.values():
                assert [r["start"] for r in group] == [date(i) for i in range(115)]
                assert [r["end"] for r in group] == [date(i+11) for i in range(115)]
                assert all(int(r["months"]) == 12 and abs(D(r["cash"])+D(r["paid"])-P-D(r["net"])) < TOL for r in group)
            for mode in ("retain", "pay"):
                subset = [r for r in rows if r["mode"] == mode]
                std = [r for r in subset if r["cost"] == "standard"]
                best = max(std, key=lambda r: D(r["net"]))
                out[f"241_fresh_{mode}"] = dict(
                    rows=len(subset), all_costs_hits=sum(D(r["net"]) >= 12*W for r in subset),
                    standard_best=[best["strategy"], best["start"], amount(best["net"])])
            continue
        for (strategy, cost, mode, start), group in groups.items():
            assert [r["month"] for r in group] == [date(i) for i in range({"2016-01":0,"2021-01":60}[start],126)]
            balance, gains, paid = D(P), [], []
            for r in group:
                assert abs(D(r["opening"])-balance) < TOL
                paid.append(D(r["paid"]))
                gains.append(D(r["closing"])+paid[-1]-balance)
                balance = D(r["closing"])
                assert abs(gains[-1]-D(r["net" if index == 0 else "gain"])) < TOL
                assert 0 <= paid[-1] <= W and (mode != "retain" or not paid[-1])
            if index == 2 and mode == "delayed":
                first = next((j+1 for j,r in enumerate(group) if D(r["closing"]) >= 160_000), len(group))
                assert all(bool(int(r["eligible"])) == (j >= first) for j,r in enumerate(group))
            if strategy not in {"blend", "fixed_ai", "spy", "qqq", "fixed_no_nvda"}:
                continue
            if start != "2016-01" or cost != "standard" or (index == 2 and mode != "delayed"):
                continue
            def month(condition):
                return next((group[i-1]["month"] for i in range(1,len(group)+1) if condition(i)), None)
            entry = dict(ending=amount(balance), paid=amount(sum(paid)), full=paid.count(W),
                         gain=amount(sum(gains)), avg=amount(sum(gains)/len(gains)),
                         first_year=amount(sum(gains[:12])), first_16=amount(sum(gains[:16])),
                         last_year=amount(sum(gains[-12:])), hits=sum(v>=W for v in gains),
                         losing=sum(v<0 for v in gains), worst=amount(min(gains)),
                         single=month(lambda i:gains[i-1]>=W),
                         trailing=month(lambda i:i>=12 and sum(gains[i-12:i])>=12*W),
                         inception=month(lambda i:sum(gains[:i])>=i*W),
                         rolling_count=sum(sum(gains[i-12:i])>=12*W for i in range(12,len(group)+1)))
            if index == 2 and any(paid):
                eligible = [g for g,r in zip(gains,group) if int(r["eligible"])]
                entry.update(wait=len(gains)-len(eligible), eligible=len(eligible),
                             opening_at_activation=amount(group[-len(eligible)]["opening"]),
                             active_gain=amount(sum(eligible)), active_covered=sum(g>=W for g in eligible),
                             active_losing=sum(g<0 for g in eligible), active_gap=amount(sum(paid)-sum(eligible)))
            out[f"{241 if index == 0 else 245}_{strategy}_{mode}"] = entry
    return out


def evidence():
    return dict(scope=sha(HERE / "Scope.md"), implementation=sha(Path(__file__)),
                inputs={p.relative_to(LAB).as_posix():sha(p) for p in SOURCES},
                rates=list(rates()), endpoints=[hurdles(n) for n in [12,16,24,36,60,96,120,180,240,300,360]],
                paths=paths(), history=history())


if __name__ == "__main__":
    result = evidence()
    path = HERE / "Arithmetic.json"
    encoded = (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode()
    if path.exists():
        assert path.read_bytes() == encoded, "Independent receipt changed"
    elif sys.argv[1:] == ["--seal"]:
        with path.open("xb") as f:
            f.write(encoded)
    else:
        raise SystemExit("Receipt missing")
    print(path.name, sha(path))
    for row in result["rates"] + result["endpoints"]:
        print(row)
    print(result["paths"])
    for key, row in result["history"].items():
        if "fixed_ai" in key or "blend" in key or "fresh" in key:
            print(key, row)
