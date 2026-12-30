"""Synthetic checks only. Run python -B test.py with Python 3.12."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from itertools import product
import json
import sys
from module import analyze, _ceiling

START = datetime(2025, 8, 1, tzinfo=UTC)
FULL = ("full", "kucoin", "0")
RESTART = ("restart", "binance", "200")


def synthetic(item):
    first, last, symbol, cents = item
    def stamp(n):
        return (START + timedelta(hours=n)).strftime("%Y-%m-%dT%H:00Z")
    return dict(decision=stamp(first), entry=stamp(first+1), exit=stamp(last), symbol=symbol,
                debit="0.50", credit=str(Decimal(50 + cents)/100), net=str(Decimal(cents)/100))


def possible(items):
    # Enumerate every subset and require disjointness for every pair of intervals.
    solutions = []
    for mask in range(1 << len(items)):
        subset = [r for i, r in enumerate(items) if mask & 1 << i]
        if all(a[1] < b[0] or b[1] < a[0] for i, a in enumerate(subset) for b in subset[:i]):
            solutions.append((len(subset), sum(t[3] for t in subset)))
    return solutions


def exhaustive():
    # First two conflict by sharing the decision. Exit hour 12 conflicts with
    # decision 12. The appointment at 18 can fit after that boundary.
    shape = [(0, 12, "SOL"), (0, 25, "ZEC"), (6, 10, "ETH"),
             (12, 17, "BTC"), (18, 25, "ZEC"), (24, 25, "SOL")]
    checks = 0
    for gains in product((-2, 0, 3), repeat=len(shape)):
        universe = [(*item, g) for item, g in zip(shape, gains)]
        for exclude in (False, True):
            items = [x for x in universe if not exclude or x[2] != "ZEC"]
            answers = possible(items)
            best = max(value for _, value in answers)
            count = max(n for n, _ in answers)
            for minimum in range(6):
                constrained = max((gain for n, gain in answers if n >= minimum), default=None)
                trial = _ceiling(sorted(items), minimum)
                assert trial == (best, constrained, count), (items, minimum, trial)
                checks += 1
    return checks


def compare_case(items, full, no_zec, case=FULL):
    key = "|".join(case)
    result = analyze({case: [synthetic(item) for item in reversed(items)]})
    assert json.loads(json.dumps(result)) == result
    row = result[key]
    assert set(row) == {"net", "no_zec", "net100", "no_zec100", "count", "count_no_zec"}
    for suffix, expected in (("", full), ("_no_zec", no_zec)):
        best, constrained, count = expected
        tag = "no_zec" if suffix else "net"
        assert row["count"+suffix] == count
        assert Decimal(row[tag]) * 100 == best
        if constrained is None:
            assert row[tag+"100"] is None
        else:
            assert Decimal(row[tag+"100"]) * 100 == constrained


def boundaries():
    def chain(n, gain=1):
        return [(30*i, 30*i+25, "ETH", gain) for i in range(n)]
    compare_case([], (0, None, 0), (0, None, 0))
    compare_case(chain(99), (99, None, 99), (99, None, 99))
    compare_case(chain(100), (100, 100, 100), (100, 100, 100))
    compare_case(chain(101), (101, 101, 101), (101, 101, 101))
    compare_case(chain(100, -1), (0, -100, 100), (0, -100, 100))
    compare_case(chain(101), (101, None, 101), (101, None, 101), RESTART)
    compare_case(chain(99)+[(2970, 2995, "ZEC", -5)], (99, 94, 100), (99, None, 99))
    compare_case(chain(99)+[(2970, 2995, "XRP", -5), (3000, 3025, "BTC", -1)],
                 (99, 98, 101), (99, 98, 101))
    # The biggest gain prevents the two shorter picks needed to reach 100.
    case = chain(98)+[(2940, 2965, "ZEC", 12), (2946, 2951, "BTC", 2), (2952, 2977, "SOL", 3)]
    compare_case(case, (110, 103, 100), (103, 103, 100))
    compare_case([(0, 12, "BTC", 5), (12, 13, "ZEC", 4), (18, 19, "SOL", 3)],
                 (8, None, 2), (8, None, 2))
    return 10


def invalid():
    row = synthetic((0, 25, "ETH", 2))
    cases = ({"credit": ""}, {"net": "0.03"}, {"debit": "0.63", "net": "-0.11"},
             {"credit": "NaN"}, {"exit": row["decision"]}, {"entry": row["exit"]})
    for patch in cases:
        try:
            analyze({FULL: [row | patch]})
        except ValueError:
            continue
        raise AssertionError(patch)
    return len(cases)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
    print(exhaustive(), "subset comparisons,", boundaries(), "boundary cases,", invalid(), "invalid cases")
