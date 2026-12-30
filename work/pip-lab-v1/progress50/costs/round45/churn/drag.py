"""Reconcile recorded price effects only where the matching hourly opens exist."""
from decimal import Decimal as D, Inexact, localcontext


def sides(row, marks):
    """Return entry and exit price drag in quote units, independently nullable.

    The source ledger labels its execution feed 'execution'. A normalized row
    can instead supply 'feed'. The signal feed never supplies missing prices.
    """
    feed = row.get("feed", row.get("execution"))
    if not feed or row.get("execution", feed) != feed:
        raise ValueError("missing or inconsistent execution feed")
    symbol, why = row["symbol"], row["reason"]
    qty, buy, sell, gross = (D(row[key]) for key in ("units", "buy", "sell", "gross"))
    if not all(v.is_finite() for v in (qty, buy, sell, gross)) or min(qty, buy, sell) <= 0:
        raise ValueError("invalid recorded lot")
    opening = marks.get((feed, symbol, row["entry"]))
    # Ideas round35/reconcile.py:91-105 and round43/reconcile.py:102-116.
    # Unrecognized reasons withhold just the exit attribution.
    closing = (marks.get((feed, symbol, row["exit"]))
               if why in ("time", "early", "stop") else None)
    for value in (opening, closing):
        if value is not None and (type(value) is not D or not value.is_finite() or value <= 0):
            raise ValueError("invalid archived open")
    with localcontext() as ctx:
        ctx.prec = 96
        ctx.traps[Inexact] = True
        # continuation/day.py:43,48-76. The recorded stop event is supplied.
        # An open alone cannot verify that the low crossed, or which hour was first.
        entry_drag = None if opening is None else qty * (buy - opening)
        exit_drag = None
        if closing is not None:
            raw = min(buy * D(".85"), closing) if why == "stop" else closing
            exit_drag = qty * (raw - sell)
        if any(v is not None and v < 0 for v in (entry_drag, exit_drag)):
            raise ValueError("recorded adverse adjustment has the wrong sign")
        if entry_drag is not None and exit_drag is not None:
            if entry_drag + exit_drag != gross - qty * (sell - buy):
                raise ValueError("recorded gross does not match the two references")
        return entry_drag, exit_drag


def tests():
    """Hand-computed examples, including an extension and an entry-hour stop."""
    entry, first, later = "2001-01-01T01:00Z", "2001-01-02T01:00Z", "2001-01-03T01:00Z"
    row = dict(feed="one", symbol="X", units="0.5", entry=entry, exit=first, reason="time",
               buy="1.002", sell="1.198", gross="0.100")
    a, b, c = (("one", "X", t) for t in (entry, first, later))
    both = {a: D("1"), b: D("1.2")}
    count = 0

    def check(trade, opens, expected):
        nonlocal count
        actual = sides(trade, opens)
        if actual != expected or any(x is not None and type(x) is not D for x in actual):
            raise AssertionError((actual, expected))
        count += 1

    def reject(trade, opens):
        nonlocal count
        try:
            sides(trade, opens)
        except ValueError:
            count += 1
            return
        raise AssertionError("invalid attribution accepted")

    drag = D(".001")
    check(row, both, (drag, drag))
    check(row, {a: D("1")}, (drag, None))
    check(row, {b: D("1.2")}, (None, drag))
    check(row, {}, (None, None))
    check(row, {("two", "X", entry): D("1"), ("one", "Y", first): D("1.2")}, (None, None))
    source = dict(row, execution="one", signal="two")
    del source["feed"]
    check(source, both, (drag, drag))
    early = dict(row, exit="2001-01-01T08:00Z", reason="early", sell="1.099", gross=".05")
    check(early, both, (drag, None))
    check(early, {**both, ("one", "X", early["exit"]): D("1.1")}, (drag, D(".0005")))
    extended = dict(row, exit=later, extended="1", sell="1.297", gross=".15")
    check(extended, both, (drag, None))
    check(extended, {**both, c: D("1.3")}, (drag, D(".0015")))
    stop = dict(row, reason="stop", sell=".850", gross="-.07415")
    check(stop, both, (drag, D(".00085")))
    check(dict(stop, exit=entry), {a: D("1")}, (drag, D(".00085")))
    check(stop, {a: D("1")}, (drag, None))
    check(stop, {b: D("1.2")}, (None, D(".00085")))
    gap = dict(stop, sell=".799", gross="-.100")
    check(gap, {a: D("1"), b: D(".8")}, (drag, D(".0005")))
    reject(dict(row, gross=".10000001"), both)
    reject(dict(row, units=".6"), both)
    reject(dict(row, execution="other"), both)
    check(dict(row, reason="unknown"), both, (drag, None))
    reject(row, {a: D("1.01")})
    reject(row, {b: D("1.19")})
    reject(row, {a: D("NaN")})
    return count
