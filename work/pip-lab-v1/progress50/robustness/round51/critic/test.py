"""Synthetic checks by default. Add archive to recheck the declared ordering exactly."""
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
from runpy import run_path
from statistics import median
import sys

m = run_path(str(Path(__file__).with_name("module.py")))
cell, daily, erase, bounds = (m[k] for k in ("cell","daily","erase","bounds"))
scale = m["SCALE"]


def synthetic():
    def trade(day, hr, end, amount):
        return (f"2026-08-{day:02d}T{hr:02d}:00Z", "SOL", f"2026-08-{end:02d}T23:00Z"),amount
    # Different holding periods. Only the entry day identifies the contribution.
    rows = dict([trade(1,1,1,11), trade(1,7,1,-7), trade(2,1,3,6), trade(4,1,5,-2)])
    assert daily(rows)=={"2026-08-01":4, "2026-08-02":6, "2026-08-04":-2}
    assert cell(rows)[3:5] == [1,2]
    assert list(map(m["scaled"],cell(rows)[5:])) == [-3,-2]
    assert F(cell(rows)[2]) == F(2,scale)
    assert F(cell(dict([trade(1,1,1,-3),trade(2,1,2,4)]))[2]) == F(1,2*scale)
    assert cell({}) == [0,"0",None,0,0,"0","0"]
    assert erase(-3,{"a":2}) == (0,-3)
    assert erase(0,{"a":2}) == (0,0)
    assert erase(3,{"a":3}) == (1,0)
    assert erase(5,{"a":3,"b":1}) == (None,None)
    assert erase(5,{"a":3,"b":2,"c":2}) == (2,0)
    # An absent date is a zero in the union, and is omitted from the intersection.
    different = [{"a":5,"x":-1}, {"b":6,"x":-2}]
    assert bounds(different,False) == [0,2,2]
    assert bounds(different,True) == [0,None,None]
    # A zero contribution on a date with a purchase is still present.
    signed = [{"a":6,"b":0,"c":-3}, {"a":-5,"b":9,"c":0}]
    assert bounds(signed,True) == [0,2,2]
    assert bounds([{"a":2,"b":3,"c":-4}]*2,True)==[2,1,1]
    assert bounds([{"a":3,"b":2},{"a":2,"b":3}],False)==[0,2,2]
    assert bounds([{},{}],True) == [0,0,0]
    # Signed subtraction, unlike the capped score, can undo a previous
    # removal. The common dates have enough positive coverage in isolation,
    # but neither actually removes both gains in the fixed order.
    conflicting = [{"a":5,"b":-6,"x":6}, {"a":-6,"b":5,"y":6}]
    assert bounds(conflicting,True) == [0,2,None]
    return 18


def independently_rank(books, common):
    # Exact rational implementation of the same order. Count coverage from
    # scratch on each prefix, never search for an alternative order.
    times = sorted({d for b in books for d in b if not common or all(d in t for t in books)})
    goals = [sum(b.values()) for b in books]
    shares = {d:sum(min(F(1),max(F(0),F(b.get(d,0),s))) for s,b in zip(goals,books) if s>0)
              for d in times}
    times.sort(key=shares.get,reverse=True)
    def erased(days):
        return all(sum(v for d,v in b.items() if d not in days)<=0 for b in books)
    single = sum(erased({d}) for d in times)
    if single:
        return [single,1,1]
    required = []
    for g, b in zip(goals,books):
        amounts = sorted((max(0,b.get(d,0)) for d in times),reverse=True)
        if sum(amounts)<g:
            return [0,None,None]
        required.append(next(i for i in range(len(times)+1) if sum(amounts[:i])>=g))
    required.append(next(i for i in range(len(times)+1)
                         if sum(shares[d] for d in times[:i])>=sum(g>0 for g in goals)))
    upper = next((i for i in range(len(times)+1) if erased(set(times[:i]))),None)
    return [0,max(required),upper]


def archive():
    histories = m["load"]()
    results = m["analyze"](None)
    assert json.loads(json.dumps(results)) == results
    entries = {}
    for key, sales in histories.items():
        amounts = list(sales.values())
        dates = {k[0][:10] for k in sales}
        grouped = {d:sum(v for k,v in sales.items() if k[0][:10]==d) for d in dates}
        entries[key] = grouped
        n,net,mid,k_sale,k_date,left_sale,left_date = results["cells"]["|".join(key)]
        assert len(amounts)==n and sum(amounts)==F(net)*scale
        assert median([F(x,scale) for x in amounts])==F(mid)
        for values, k, left in ((amounts,k_sale,left_sale), (grouped.values(),k_date,left_date)):
            descending = sorted(values,reverse=True)
            assert sum(descending[k:])==F(left)*scale<=0
            assert k==0 or sum(descending[k-1:])>0
    for window, label in product(m["START"], (*m["FEES"],"all")):
        books = [b for (w,f,fee),b in entries.items() if window==w and label in ("all",fee)]
        for scope in ("union","common"):
            assert independently_rank(books,scope=="common")==results["joint"][window+"|"+label][scope]
    print("Eight ledger checks and twelve joint bound comparisons passed")


if __name__=="__main__":
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    assert sys.version_info[:2]==(3,12) and sys.argv[1:] in ([],["archive"])
    print(synthetic(),"synthetic checks passed")
    if sys.argv[1:]:
        archive()
