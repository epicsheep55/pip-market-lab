"""PIP-433. Adapted from the independent PIP-426 synthetic fixtures. Synthetic decisions only. Exact expected results use rational lots."""
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal as D
from fractions import Fraction as Q
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from runpy import run_path


root = Path(__file__).resolve().parents[1]
assert sha256((root/"Plan.md").read_bytes()).hexdigest() == (
    "036125ec1be1746d63de685d5a8964c9dd6177da53c6505b16b1fa7bbe98f994")
code = root/"retest"/"primary.py"
pin = sha256(code.read_bytes()).hexdigest()
assert pin == "71584cd4decf225a8e08fbf2cab9ec154cb0630a291a25e7d302320b8cc68b14"
seal = (code.parent/"Freeze.json").read_bytes()
assert sha256(seal).hexdigest() == "5eeff3f2d3ac095dd9cb9a3284c32021c5c1e3fa7411a2f1adea37e28d6df43f"
assert pin.encode() in seal
print("Primary SHA-256", pin)
api = run_path(str(code))
evaluate, Unpriced = api["evaluate"], api["Unpriced"]
start = int(datetime(2001, 1, 31, tzinfo=UTC).timestamp())
cap = D(".62")
terms = dict(minimum=".01", maximum="10", step="1", tick=".0001",
             quote_min=".10", quote_max="100", min_funds=".10")
totals = Counter()


def t(h):
    return start + 3600*h


def stamp(h):
    return datetime.fromtimestamp(t(h), UTC).strftime("%Y-%m-%dT%H:00Z")


def bars(entry=".4990", last=".5100"):
    book = {t(-1): dict(close=D(entry))}
    book.update({t(h): dict(open=D(".50"), low=D(".49"), close=D(".50"))
                 for h in range(1, 49)})
    book[t(1)].update(open=D(entry), low=min(D(".49"), D(entry)))
    book[t(49)] = dict(open=D(last), low=D(".11"), close=D(".12"))
    return book


def exact(micro, raw_entry, raw_exit, h, reason, units=1, tick=".0001", decision=0):
    tick, q = Q(tick), Q(units)
    fixed = Q(micro, 1_000_000)
    buy = tick*ceil(Q(raw_entry)*Q(1001,1000)/tick)
    sell = tick*floor(Q(raw_exit)*Q(999,1000)/tick)
    debit = q*buy*Q(1001,1000)+fixed
    credit = q*sell*Q(999,1000)-fixed
    return dict(entry=stamp(decision+1), exit=stamp(decision+h), reason=reason,
                units=q, buy=buy, sell=sell, debit=debit, credit=credit, net=credit-debit,
                gross=q*(Q(raw_exit)-Q(raw_entry)))


def confirm(group, book, micro, raw, h=49, quantity=1, rule=terms, ceiling=cap):
    status, result = evaluate(start, ceiling, rule, book, micro)
    expected = exact(micro, book[t(1)]["open"], raw, h, "time" if h==49 else "stop",
                     quantity, rule["tick"])
    assert status == "ok" and result == expected, (group, micro, h, result, expected)
    assert result["debit"] <= ceiling
    totals[group] += 1
    return result


def missing(group, book, micro, paid=True):
    try:
        evaluate(start, cap, terms, book, micro)
    except Unpriced as issue:
        expected = Q(".4999995") + Q(micro, 1_000_000) if paid else 0
        assert issue.debit == expected, (group, issue.debit, expected)
        totals[group] += 1
        return
    raise AssertionError(("missing price accepted", group))


threshold = D(".424575")
for fee in (0,200):
    normal = confirm("scheduled", bars(), fee, ".51")
    assert normal["buy"] == D(".4995") and normal["sell"] == D(".5094")
    for h in range(1,49):
        book = bars()
        book[t(h)]["low"] = threshold
        if h < 48:
            book[t(h+1)] = dict(open=".11", low=".10", close=".12")
        stop = confirm("first touch", book, fee, threshold, h)
        assert stop["sell"] == D(".4241")
        book = bars()
        book[t(h)]["low"] = D(".4245750000000000000000000001")
        confirm("above threshold", book, fee, ".51")
        if h > 1:
            book[t(h)] = dict(open=".4000", low=".29", close=".50")
            confirm("worse gap", book, fee, ".4000", h)
        for field in ("low", "close"):
            book = bars()
            del book[t(h)][field]
            missing("unpriced held mark", book, fee)

    for h in range(1,49):
        book = {time: row for time, row in bars().items() if time <= t(h)}
        book[t(h)]["low"] = D(".4000")
        del book[t(h)]["close"]
        confirm("stop before close", book, fee, threshold, h)
    for h in range(2,49):
        book = bars()
        book[t(h)] = dict(low=".3000", close=".4900")
        missing("no gap price", book, fee)
    book = bars()
    book[t(49)] = dict(open=".4000")
    confirm("opening only at expiry", book, fee, ".4000")
    book = bars()
    del book[t(49)]
    book[t(50)] = dict(open=".5050")
    missing("no later substitute", book, fee)
    for h in (48,49):
        book = bars()
        book[t(h)] = dict(open=".05", low=".04", close=".06")
        missing("ineligible sale", book, fee)
    for h, field, bad in ((47,"close",D("NaN")), (48,"low","0"), (49,"open",D("Infinity"))):
        book = bars()
        book[t(h)][field] = bad
        missing("malformed late record", book, fee)
    for h in (-1,1):
        book = bars()
        del book[t(h)]
        missing("no prepayment", book, fee, paid=False)

    # The principal floor applies only to the purchase. A valid stop sale may
    # yield much less. One tick below, the purchase is an ordinary refusal.
    confirm("minimum principal", bars(".4195"), fee, ".51")
    assert evaluate(start, cap, terms, bars(".4194"), fee) == ("close", None)
    totals["minimum principal"] += 1
    for field in ("quote_min", "min_funds"):
        confirm("stress threshold", bars(), fee, ".51", rule=terms | {field: ".4241"})
        assert evaluate(start, cap, terms | {field: ".4241001"}, bars(), fee) == ("close", None)
        totals["stress threshold"] += 1
    exact_cap = D(".4999995")+D(fee)/1_000_000
    confirm("exact debit cap", bars(), fee, ".51", ceiling=exact_cap)
    assert evaluate(start, exact_cap-D(".0000001"), terms, bars(), fee) == ("close", None)
    totals["exact debit cap"] += 1
    for opening, last, buy, sell in ((".50",".50",".5005",".4995"),
                                     (".5000000000000001",".4999999999999999",".5006",".4994")):
        item = confirm("adverse tick", bars(opening,last), fee, last)
        assert item["buy"] == D(buy) and item["sell"] == D(sell)
    units = 1 if fee else Q(5,4)
    quarter = terms | {"step": ".25"}
    confirm("fee changes step", bars(".4949"), fee, ".51", quantity=units, rule=quarter)
    book = bars(".4949")
    book[t(48)]["low"] = D(".4")
    confirm("fee changes step", book, fee, ".42109", 48, units, quarter)

    # A high first-day opening never replaces the second-day opening.
    # Later quotes also cannot repair an expired or missing sale.
    book = bars()
    book[t(25)].update(open=D(".8300"), close=D(".8100"))
    book[t(49)] = dict(open=D(".5300"), low=None, close=None)
    book[t(73)] = dict(open=D(".9100"))
    confirm("only second-day opening", book, fee, ".53")
    del book[t(49)]["open"]
    missing("third day cannot repair second", book, fee)

    # A nondecimal lot grid and a multi-digit price tick force genuine
    # rounding to a multiple, not rounding to a fixed number of places.
    odd = terms | {"step": ".125", "tick": ".00025"}
    item = confirm("fractional lot grid", bars(), fee, ".5100",
                   quantity=Q(9,8), rule=odd)
    assert item["sell"] == D(".50925")
    book = bars()
    book[t(48)] = dict(open=".3000", low=".2700", close=".5200")
    confirm("fractional gap", book, fee, ".30", 48, Q(9,8), odd)

    # The exact same sixth nomination must use one unit after five prior
    # losses but 1.25 units in a fresh account. Share only identical keys.
    loss = exact(fee, ".4990", ".1100", 6, "stop")
    remaining = 8 + 5*loss["net"]
    assert remaining < Q("6.20") <= remaining - loss["net"]
    sequence = {t(h): "SOL" if h <= 60 and h%12 == 0 else "" for h in range(0,114,6)}
    for failure in ("", "close", "low", "opening", "ineligible"):
        book = {t(h): dict(open=".5", low=".49", close=".5") for h in range(-1,114)}
        for d in range(0,60,12):
            book[t(d-1)]["close"] = ".4990"
            book[t(d+1)]["open"] = ".4990"
            book[t(d+6)] = dict(open=".1100", low=".1000", close=".1100")
        book.update({k+60*3600:v for k,v in bars(".487").items()})
        if failure in ("close", "low"):
            del book[t(108)][failure]
        elif failure == "opening":
            del book[t(109)]["open"]
        elif failure == "ineligible":
            book[t(109)] = dict(open=".05", low=".04", close=".06")
        prices = api["Prices"]({("synthetic","SOL"):book},{"SOL":quarter})
        for reuse in (False, True):
            for full in (True, False):
                cash = remaining if full else Q(8)
                budget = min(cash/10,Q(".62"))
                q = 1 if full else Q(5,4)
                final = exact(fee,".487",".51",49,"time",q,decision=60)
                assert final["debit"] <= budget
                window = "full" if full else "restart"
                row, sales, reviews, issue = api["account"](
                    t(0 if full else 60),t(114),(window,"synthetic",fee),
                    sequence,(D(8),D(8)),prices)
                assert len(sales) == (5 if full else 0) + int(not failure)
                if failure:
                    assert issue["debit"] == final["debit"] == row["outstanding_debit"]
                    assert row["unresolved"] == 1 and row["missing"] == 1
                    assert row["cash"] == row["no_best"] == row["no_asset"] == ""
                    assert row["remaining_cash"] == cash - final["debit"]
                    assert reviews[-1]["status"] == "unresolved"
                    totals["reused outstanding debit" if reuse else "outstanding debit"] += 1
                else:
                    assert not issue and row["outstanding_debit"] == 0
                    assert row["cash"] == cash+final["net"]
                    assert sales[-1]["cap"] == budget
                    assert all(sales[-1][k] == v for k,v in final.items())
                    totals["reused sized sale" if reuse else "sized sale"] += 1


assert pin == sha256(code.read_bytes()).hexdigest()
for name, n in totals.items():
    print(name, n)
print("Total synthetic cases", sum(totals.values()))
