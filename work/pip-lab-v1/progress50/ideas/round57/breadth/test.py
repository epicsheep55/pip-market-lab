"""Synthetic exact arithmetic, rejection priority and historical clock checks."""
from decimal import Decimal as D, localcontext


def test(gate):
    guard, evaluate, names = gate["guard"], gate["evaluate"], gate["SYMS"]
    r = dict(minimum=D(".001"), maximum=D(10000), tick=D(".001"), step=D(".001"),
             quote_min=D(".01"), min_funds=D(".01"), quote_max=D(10000))
    prior, latest = D(".998"), D("1.003")
    tie = guard(r, prior, latest, 0)
    assert tie == dict(status="nonpositive", units=D(".620"), buy=D(".999"),
                       sell=D("1.001"), debit=D(".61999938"), credit=D(".61999938"), net=D(0))
    extra = guard(r, prior, latest, 200)
    assert extra["units"] == D(".619") and extra["net"] == D("-.0004")
    assert extra["status"] == "nonpositive"
    count = 2
    for rule, first, last, expected in (
            (r, D(1000), D(".0001"), "buy"),
            (dict(r, min_funds=D(".55")), prior, latest, "buy"),
            (dict(r, maximum=D(".5")), prior, latest, "buy"),
            (dict(r, minimum=D(1)), prior, latest, "buy"),
            (dict(r, step=D(".4")), prior, latest, "buy"),
            (dict(r, quote_max=D(".63")), prior, D(3), "sell"),
            (r, prior, D(".01"), "sell"),
            (r, prior, D(".001"), "sell")):
        for m in (0, 200):
            row = guard(rule, first, last, m)
            assert row["status"] == expected and all(row[k] == "" for k in gate["AMOUNTS"])
            count += 1
    with localcontext() as ctx:
        ctx.prec = 2
        assert guard(r, prior, latest, 0) == tie and guard(r, prior, latest, 200) == extra
    count += 2
    history = {s: [D(1)]*168 for s in names}
    assert evaluate(history, "", {}) == (dict(candidate="", base="blank", extra="blank", winner=""), [])
    count += 1
    for symbol in names:
        sample = {s: seq.copy() for s, seq in history.items()}
        sample[symbol][-25] = prior
        sample[symbol][-1] = D("1.01")
        rank, checks = evaluate(sample, symbol, {symbol:r})
        assert rank == dict(candidate=symbol, base="pass", extra="pass", winner=symbol)
        assert [c["micro"] for c in checks] == [0, 200]
        assert all(c["prior"] == prior and c["latest"] == D("1.01") for c in checks)
        sample[symbol][-1] = D("1.00210")
        fine = dict(r, tick=D(".00001"))
        rank, checks = evaluate(sample, symbol, {symbol:fine})
        assert rank == dict(candidate=symbol, base="pass", extra="nonpositive", winner="")
        assert checks[0]["net"] > 0 > checks[1]["net"]
        count += 2
        for i in range(168):
            broken = {**history, symbol:history[symbol].copy()}
            broken[symbol][i] = (D(0), D(-1), D("NaN"), D("Infinity"), 1)[i % 5]
            try:
                evaluate(broken, "", {})
            except ValueError:
                count += 1
            else:
                raise AssertionError("Invalid hourly close accepted")
    for bad in ({}, {**history, "SOL": history["SOL"][1:]}, {**history, "SOL": history["SOL"]+[D(1)]}):
        try:
            evaluate(bad, "BTC", {"BTC":r})
        except ValueError:
            count += 1
        else:
            raise AssertionError("Incomplete or extra hours accepted")
    return count
