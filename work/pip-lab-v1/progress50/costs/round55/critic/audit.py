"""PIP-410. Independent integer cash walks over three archived CSVs only."""
import csv
from collections import Counter
from fractions import Fraction as F
from itertools import product
from math import lcm


BASES = tuple(product(("full", "restart"), ("kucoin", "binance"), (0, 200, 600, 30_000)))
FEES = (600, 30_000)
REVIEW, ENTRY, EXIT = range(3)


def _groups(prior, filename):
    groups = {k: [] for k in BASES}
    with (prior / filename).open(encoding="utf-8-sig", newline="") as inp:
        reader = csv.DictReader(inp, strict=True)
        assert len(set(reader.fieldnames)) == len(reader.fieldnames)
        for row in reader:
            key = row["window"], row["feed"], int(row["micro"])
            assert key in groups and None not in row and None not in row.values()
            groups[key].append(row)
    return groups


def _stream(account, reviews, sales):
    """Independently reconcile cash and order events, scaling all amounts exactly."""
    assert int(account["missing"]) == int(account["unresolved"]) == 0
    assert not account["problem"] and F(account["outstanding_debit"]) == 0
    assert len(reviews) == int(account["reviews"]) and len(sales) == int(account["sales"]) > 0
    timeline, orders = [], {}
    last = ""
    for r in reviews:
        d, status = r["decision"], r["status"]
        assert d > last
        last = d
        cash = F(r["available"])
        if status in ("blank", "busy", "late"):
            assert r["cap"] == ""
            cap = None
        else:
            assert status in ("close", "open", "bought")
            cap = F(r["cap"])
            assert cap == min(F(62, 100), cash/10)
            if status == "bought":
                orders[d] = (r["symbol"], cap)
        timeline.append((d, REVIEW, cap, cash))
    last = ""
    for s in sales:
        assert last < s["decision"] < s["entry"] <= s["exit"]
        last = s["exit"]
        debit, credit = F(s["debit"]), F(s["credit"])
        assert orders.pop(s["decision"]) == (s["symbol"], F(s["cap"]))
        assert 0 < debit <= F(s["cap"]) and credit > 0 and credit - debit == F(s["net"])
        timeline.append((s["entry"], ENTRY, debit, None))
        timeline.append((s["exit"], EXIT, credit, F(s["settled"])))
    assert not orders

    # At the same UTC hour a review sees pre-sale cash. A stop on entry
    # pays its purchase first. Keep only funding-relevant events for searches.
    timeline.sort(key=lambda t: (t[0], t[1]))
    start, scale = F(8), 1_000_000
    walk = []
    for at, kind, amount, recorded in timeline:
        if kind == ENTRY:
            assert 10 * amount <= start
            start -= amount
        elif kind == EXIT:
            start += amount
        if recorded is not None:
            assert start == recorded, ("prior cash", at, start, recorded)
        if amount is not None:
            scale = lcm(scale, amount.denominator)
            walk.append((at, kind, amount))
    assert start == F(account["cash"]) == F(account["remaining_cash"])
    assert sum(k == REVIEW for _, k, _ in walk) == int(account["assessed"]) > 0
    return scale, [(at, k, int(x * scale)) for at, k, x in walk], int(start * scale)


def _first(test):
    """Initial successful count need not exist, including a zero original gain."""
    if test(0):
        return 0
    lo, hi = 0, 1
    while not test(hi):
        lo, hi = hi, 2*hi
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if test(mid):
            hi = mid
        else:
            lo = mid
    assert not test(hi-1) and test(hi)
    return hi


def _bounds(scale, timeline, ending, fee_micro):
    fee = fee_micro * (scale // 1_000_000)
    start, cap = scale * 8, 62 * scale // 100
    assert fee > 0 and scale % 1_000_000 == 0

    def stop(count, gates):
        available = start - count * fee
        for date, kind, value in timeline:
            if kind == REVIEW:
                if gates and min(10*cap, available) != 10*value:
                    return date
            elif kind == ENTRY:
                if value > cap or 10*value > available:
                    assert not gates, "unfunded debit before a changed gate"
                    return date
                available -= value
            else:
                available += value
        assert available == ending - count*fee
        return ""

    gain_first = _first(lambda n: ending - n*fee <= start)
    change = _first(lambda n: stop(n, True))
    failure = _first(lambda n: stop(n, False))
    assert 0 < change <= failure
    gain = gain_first - 1 if gain_first else None
    guaranteed = upper = None
    if gain is not None:
        guaranteed, upper = min(gain, change-1), min(gain, failure-1)
        for n, gates in ((guaranteed, True), (upper, False)):
            assert not stop(n, gates) and ending - n*fee > start
            assert stop(n+1, gates) or ending - (n+1)*fee <= start
    return dict(gain_max=gain, gain_first=gain_first, gate_max=change-1,
                gate_first=stop(change, True), debit_max=failure-1,
                debit_first=stop(failure, False), guaranteed=guaranteed, upper=upper)


def _compare(expected, actual):
    for field, value in expected.items():
        assert type(actual[field]) is type(value) and actual[field] == value, (field, actual[field], value)


def check(prior, rows):
    accounts, reviews, sales = (_groups(prior, name) for name in
                                 ("Accounts.csv", "Reviews.csv", "Sales.csv"))
    given = {}
    for r in rows:
        k = (r["window"], r["feed"], r["micro"]), r["fee_micro"]
        assert type(r["micro"]) is type(r["fee_micro"]) is int and k not in given
        given[k] = r
    assert given.keys() == set(product(BASES, FEES))
    checked = Counter()
    for key in BASES:
        account, = accounts[key]
        path = _stream(account, reviews[key], sales[key])
        checked["accounts"] += 1
        checked["reviews"] += len(reviews[key])
        checked["assessed"] += int(account["assessed"])
        checked["sales"] += len(sales[key])
        for charge in FEES:
            expected = _bounds(*path, charge)
            _compare(expected, given[key, charge])
            checked["cases"] += 1
            checked["fields"] += len(expected)
    return dict(checked)


def tests():
    """Synthetic chronological controls only. No original archive is needed."""
    account = dict(missing=0, unresolved=0, problem="", outstanding_debit=0, reviews=4,
                   assessed=2, sales=2, cash="8.06", remaining_cash="8.06")
    reviews = [dict(decision="a", symbol="X", status="bought", cap=".62", available="8"),
               dict(decision="c", symbol="Y", status="busy", cap="", available="7.4"),
               dict(decision="d", symbol="Y", status="bought", cap=".62", available="7.85"),
               dict(decision="f", symbol="", status="blank", cap="", available="8.06")]
    sales = [dict(decision="a", symbol="X", entry="b", exit="c", debit=".6", credit=".45",
                  net="-.15", settled="7.85", cap=".62"),
             dict(decision="d", symbol="Y", entry="e", exit="e", debit=".58", credit=".79",
                  net=".21", settled="8.06", cap=".62")]
    path = _stream(account, reviews, sales)
    large = _bounds(*path, 30_000)
    assert large == dict(gain_max=1, gain_first=2, gate_max=55, gate_first="d",
                         debit_max=66, debit_first="b", guaranteed=1, upper=1)
    small = _bounds(*path, 600)
    assert small == dict(gain_max=99, gain_first=100, gate_max=2750, gate_first="d",
                         debit_max=3333, debit_first="b", guaranteed=99, upper=99)

    def single(net):
        return _bounds(1_000_000, [("a", REVIEW, 620_000), ("b", ENTRY, 600_000),
                                   ("c", EXIT, 600_000+net)], 8_000_000+net, 600)
    for delta in (0, -1):
        result = single(delta)
        assert result["gain_first"] == 0 and result["gain_max"] is result["guaranteed"] is result["upper"] is None
    for delta, expected in ((1, 0), (600, 0), (601, 1)):
        result = single(delta)
        assert result["guaranteed"] == result["gain_max"] == result["upper"] == expected
    assert (single(2_400_000)["guaranteed"], single(2_400_000)["upper"]) == (3000, 3333)
    # At count 59 the second and third caps change. Return the earlier one, even
    # though a later review had less original slack. Stop before later entries.
    stream = [("a", REVIEW, 620_000), ("b", ENTRY, 600_000), ("c", EXIT, 560_000),
              ("d", REVIEW, 620_000), ("e", ENTRY, 600_000), ("f", EXIT, 599_999),
              ("g", REVIEW, 620_000), ("h", ENTRY, 600_000), ("i", EXIT, 640_002)]
    result = _bounds(1_000_000, stream, 8_000_001, 30_000)
    assert result["gate_first"] == "d" and result["gate_max"] == 58
    for field, wrong in (("gain_max", 2), ("gate_first", "a"), ("debit_first", "d"),
                         ("gate_max", 54), ("upper", 66), ("gain_first", True)):
        try:
            _compare(large, large | {field: wrong})
        except AssertionError:
            continue
        raise AssertionError(("missed false claim", field))
    return 15
