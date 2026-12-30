"""Read-only analytic certificate check. Python 3.12 -B -I -S test.py."""
from fractions import Fraction as F
from heapq import nlargest
from pathlib import Path
from runpy import run_path
import sys
from time import monotonic

m = run_path(str(Path(__file__).with_name("module.py")))
capacity, grouped, remaining = m["capacity"], m["grouped"], m["remaining"]


def synthetic():
    records = [
        [("a",10), ("a",-6), ("b",7), ("c",-1)],
        [("a",5), ("b",-2), ("d",7)],
    ]
    vectors = grouped(records)
    common, union = set.intersection(*map(set,vectors)), set.union(*map(set,vectors))
    assert common == {"a","b"} and union == {"a","b","c","d"}
    assert vectors[0]["a"] == 4 and vectors[0]["d"] == 0 and "d" not in vectors[0]
    assert capacity(vectors,union,(0,1),1) == F(9,10)
    assert capacity(vectors,common,(0,1),2) == F(14,10)
    assert capacity(vectors,union,(0,1),2) == F(16,10)
    assert capacity(vectors,union,(0,1),4) == F(21,10)  # Ignore a negative score in an at-most-k bound.
    assert remaining(records,["b","d"]) == [3,5]
    assert remaining(records,["a","b","d"]) == [-1,0]
    assert m["witness"](vectors,union,3) == ["a","b","d"]
    for bad, args in ((remaining,(records,["a","a"])), (capacity,(grouped([[("a",0)]]),{"a"},(0,),1))):
        try:
            bad(*args)
        except ValueError:
            continue
        raise AssertionError("Invalid certificate accepted")
    return 11


def historical():
    sales = m["archive"]()
    report = m["analyze"]()
    totals = [sum(x for _,x in ledger) for ledger in sales]
    dates = [{d for d,_ in ledger} for ledger in sales]
    for name, k, universe in (("common",6,set.intersection(*dates)), ("union",5,set.union(*dates))):
        result = report[name]
        selected = set(result["dates"])
        assert len(selected) == result["lower"] == result["upper"] == k and selected <= universe
        # Recompute the proof by integer cross-multiplication and direct
        # per-day filtering. This uses no capacity or witness helper.
        scores = []
        for day in universe:
            a = sum(g for d,g in sales[0] if d == day)
            b = sum(g for d,g in sales[2] if d == day)
            scores.append(a if name=="common" else a*totals[2]+b*totals[0])
        cap = sum(nlargest(k-1, (max(0,x) for x in scores)))
        target = totals[0] if name=="common" else 2*totals[0]*totals[2]
        assert cap < target
        left = [sum(g for d,g in ledger if d not in selected) for ledger in sales]
        assert max(left)<=0
        for day in selected:
            fewer = selected-{day}
            assert any(sum(g for d,g in ledger if d not in fewer)>0 for ledger in sales)
        print(name, len(universe), "days, required", k, "ceiling/target", F(cap,target),
              "witness", result["dates"], "retained trillionths", left)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
    assert sys.flags.isolated and sys.flags.no_site
    begin = monotonic()
    print(synthetic(),"synthetic checks passed")
    historical()
    assert monotonic()-begin < 30
