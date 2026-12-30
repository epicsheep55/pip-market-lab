"""Cross-check integer reserve differences with an independent rational oracle."""
from collections import Counter
from fractions import Fraction as F
import hashlib
import json
from math import ceil, floor
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from replay import evaluate


def exact(x, y, physical, rates, mark, cut, changed):
    def missing(name):
        return name, None, None
    discount = 1-F(cut,10_000)
    price = F(mark,10**9)
    fees = [F(i,10_000) for i in rates]
    def charges(amount):
        return [ceil(amount*r) for r in fees]
    budget = floor(620_000/price*discount)
    if not budget:
        return missing("entry_no_lamports")
    rough = floor(budget / (1 + sum(fees)))
    bill = charges(rough)
    gross = min(rough, budget-sum(bill))
    if gross < 2:
        return missing("entry_net_zero")
    real_in = gross-1
    qty = floor(F(x*real_in, y+real_in))
    if not qty:
        return missing("entry_lot_zero")
    if F(qty*y, real_in*x) < F(99,100):
        return missing("entry_impact")
    if changed:
        x,y,physical = x-qty, y+gross+bill[0], physical+gross+bill[0]
    resale = floor(F(y*qty,x+qty))
    if not resale:
        return missing("exit_gross_zero")
    commission = charges(resale)
    if resale-commission[0] > physical:
        return missing("exit_reserve")
    net = resale-sum(commission)
    if net <= 0:
        return missing("exit_cost")
    if F(resale*x,qty*y)< F(99,100):
        return missing("exit_impact")
    returned = floor(net*price*discount)
    if not returned:
        return missing("exit_rounded_zero")
    return "priced", returned, returned - 2 * ceil(price * 50_000)


def suite():
    tally = Counter()
    def check(arg, status=None):
        actual = evaluate(*arg)
        if actual != exact(*arg) or (status and status != actual[0]):
            raise ArithmeticError("Synthetic price disagreement")
        tally[actual[0]] += 1
    blank = (0,0,0,0)
    # With G=101, effective 100, ideal 10,000/99, a 100-unit lot hits 99% exactly.
    m = 620_000_000_000_000//101
    check((10_000, 9_900, 9_900, blank, m, 0, False), "exit_impact")
    check((9_999, 9_900, 9_900, blank, m, 0, False), "entry_impact")
    check((10_000, 9_900, 9_900, blank, m, 9_999, False), "entry_no_lamports")
    check((10_000, 9_900, 9_900, blank, 620_000_000_000_000, 0, False), "entry_net_zero")
    check((1,10**10,10**10, blank, 100_000_001, 0, False), "entry_lot_zero")
    check((10**10,10**10,1, blank, 100_000_001, 0, False), "exit_reserve")
    # Distinguish per-component ceilings and two individually rounded network legs.
    example = (10**10,10**10,10**10, (7,11,3,1), 100_000_001, 0, False)
    check(example, "priced")
    _, gross, net = evaluate(*example)
    if gross-net!=10_002:
        raise ValueError("Per-leg rounding lost")
    for cut in range(10_000):
        for flag in (False,True):
            check((2**41+31, 10**10+17, 10**9, (11,17,5,3), 123_456_789, cut, flag))
    rng = random.Random(181)
    for _ in range(2_000):
        check((rng.randrange(1,10**12), rng.randrange(1,10**11), rng.randrange(1,10**7),
               tuple(rng.randrange(0,100) for _ in range(4)),rng.randrange(1,10**9),
               rng.randrange(10_000),bool(rng.randrange(2))))
    bad_inputs = [(0,False),(1,0),(2,-1),(3,(1,2,3)),(3,(0,0,0,False)),
                  (4,0),(5,-1),(5,10_000),(5,False),(6,1)]
    for column, bad in bad_inputs:
        values = list(example)
        values[column] = bad
        try:
            evaluate(*values)
        except ValueError:
            continue
        raise ArithmeticError("Malformed input accepted")
    return dict(synthetic_only=True, comparisons=sum(tally.values()), outcomes=tally,
                invalid_inputs=len(bad_inputs), python=sys.version.split()[0],
                hashes={path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                        for path in (HERE/"Plan.md", HERE/"replay.py", Path(__file__))})


if __name__=="__main__":
    outcome = suite()
    path = HERE/"Seal.json"
    saved = json.dumps(outcome, indent=2, sort_keys=True)+"\n"
    if sys.argv[1:]==["--record"]:
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(saved)
    if path.read_text(encoding="utf-8")!=saved:
        raise ValueError("Independent seal mismatch")
    print(saved)
