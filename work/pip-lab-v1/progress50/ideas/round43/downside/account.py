"""PIP-377. Exercise the scheduler itself with invented decisions and orders."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path

here = Path(__file__).resolve().parent
code = here.parent / "retest" / "primary.py"
print("primary.py SHA-256", sha256(code.read_bytes()).hexdigest())
print("renew.py SHA-256", sha256((code.parent / "renew.py").read_bytes()).hexdigest())
account = run_path(str(code))["account"]
fixtures = run_path(str(here / "fixtures.py"))
hour, stamp, debit, sale, prices, RULE = (
    fixtures[k] for k in ("hour", "stamp", "debit", "sale", "prices", "RULE"))
A, B, feed = "BNB", "ETH", "synthetic"
counts = Counter()


def simulate(micro, picks, bars, orders, end=60):
    def epoch(label):
        return int(datetime.fromisoformat(label).timestamp())
    c = dict(START={"full": hour(0)}, END=hour(end), epoch=epoch)
    schedule = [(hour(d), {feed: picks.get(d, "")}) for d in range(0, end, 6)]
    quotes = {(feed, micro, hour(d), A): dict(origin="fixture", symbol=A, **row)
              for d, row in orders.items()}
    cache = dict(first={}, exits={}, new=[], uses=Counter())
    return account(c, ("full", feed, micro), schedule, (D(8), D(8)), quotes,
                   {(feed, A): bars}, {A: RULE}, cache, {})


def original(h, micro, stop=None):
    end = 25 if stop is None else stop
    details = sale(end, "time" if stop is None else "stop",
                   ".5100" if stop is None else ".1100", micro)
    details.update(entry=stamp(h+1), exit=stamp(h+end), status="ok")
    return details


def repeat(h, micro):
    # An eligible repeat can itself stop at its entry. Its return cannot
    # influence renewal or ever enter cash while the principal is occupied.
    buy = D(".6006")
    stop_sell = D(".5099")
    original_cost = debit(".6000", micro)
    credit = stop_sell*D(".999") - D(micro)/1_000_000
    return dict(status="ok", entry=stamp(h+1), exit=stamp(h+1), reason="stop",
                units=1, buy=buy, sell=stop_sell, debit=original_cost, credit=credit,
                gross=buy*D(".85")-D(".6000"), net=credit-original_cost)


def check(label, *tests):
    assert all(tests), (label, counts[label], tests)
    counts[label] += 1


for micro in (0, 200):
    standard = original(0, micro)
    shadow = repeat(18, micro)
    terms = {0: standard, 18: shadow}
    for fresh in (A, B, ""):
        for later in (A, B, ""):
            x, sales, reviews, renewals, gap = simulate(
                micro, {0: A, 6: A, 12: A, 18: fresh, 24: later}, prices(), terms)
            expected = sale(49, "time", ".52", micro) if fresh == A else standard
            check("only D+18", not gap, len(sales) == len(renewals) == 1,
                  x["cash"] == 8+expected["net"], sales[0]["exit"] == expected["exit"],
                  renewals[0]["status"] == ("extended" if fresh == A else "different"))

    every = {d: A for d in range(0, 60, 6)}
    x, sales, reviews, renewals, gap = simulate(micro, every, prices(), terms)
    check("one extension only", not gap, len(sales) == len(renewals) == 1,
          sales[0]["exit"] == stamp(49), sales[0]["debit"] == standard["debit"],
          x["cash"] == 8+sale(49, "time", ".52", micro)["net"],
          [r["status"] for r in reviews] == ["bought"] + ["busy"]*8 + ["late"])

    for field in ("net", "gross", "credit", "debit", "exit", "units"):
        out = simulate(micro, every, prices(), {0: standard, 18: shadow | {field: 999}})
        check("repeat economics unused", out == (x, sales, reviews, renewals, gap))

    for h in (24, 48, 49):
        book = prices()
        del book[hour(h)]
        x, sales, reviews, renewals, gap = simulate(micro, every, book, terms)
        check("no invented proceeds", bool(gap), not sales, x["cash"] == "",
              x["unresolved"] == 1, x["remaining_cash"] == 8-standard["debit"],
              x["outstanding_debit"] == standard["debit"])

    out, sales, reviews, renewals, gap = simulate(micro, every, prices(), {0: standard})
    check("missing required repeat", bool(gap), not sales, out["cash"] == "",
          out["outstanding_debit"] == standard["debit"])
    out, sales, reviews, renewals, gap = simulate(micro, {0: A, 18: A}, prices(),
                                                   {0: standard}, end=48)
    check("late repeat unnecessary", not gap, len(sales) == 1,
          renewals[0]["status"] == "late", sales[0]["exit"] == stamp(25))

    # A stop on the assessment hour preserves the commitment, but cannot
    # fund another order in that hour. The next eligible review is hour 30.
    for override in (True, False):
        bars = prices()
        for h in range(50, 56):
            bars[hour(h)] = dict(open=".5000", low=".4900", close=".5000")
        bars[hour(31)]["open"] = ".4990"
        bars[hour(55)]["open"] = ".5100"
        if override:
            bars[hour(24)] = dict(open=".1100", low=".1100", close=".1100")
        first = original(0, micro, stop=24) if override else standard
        stream = {0: A, 18: A if override else B, 24: A, 30: A}
        out, sales, reviews, renewals, gap = simulate(
            micro, stream, bars, {0: first, 18: shadow, 30: original(30, micro)})
        check("occupation and reentry", not gap, len(sales) == 2,
              renewals[0]["status"] == ("extended" if override else "different"),
              reviews[4]["status"] == "busy", reviews[5]["status"] == "bought",
              sales[1]["entry"] == stamp(31), out["cash"] == 8+first["net"]+standard["net"])

    # Four made-up gaps leave just enough for the first lot but not for the
    # D+18 repeat after paying the fifth debit. Without subtracting the debit
    # the repeat incorrectly qualifies at the original 62-cent cap.
    events = {d: A for d in (0, 12, 24, 36, 48, 66)}
    bars = {hour(h): dict(open=".5000", low=".4900", close=".5000") for h in range(108)}
    terms = {}
    for d in (0, 12, 24, 36):
        bars[hour(d+1)]["open"] = ".4990"
        bars[hour(d+6)] = dict(open=".1100", low=".1100", close=".1100")
        terms[d] = original(d, micro, stop=6)
    for t, bar in prices().items():
        bars[t+48*3600] = bar
    terms[48] = original(48, micro)
    terms[66] = repeat(66, micro)
    cash = 8 + 4*terms[0]["net"]
    expected_cap = (cash - terms[48]["debit"])/10
    assert expected_cap < terms[66]["debit"] < D(".62") < cash/10
    out, sales, reviews, renewals, gap = simulate(micro, events, bars, terms, end=108)
    check("remaining cash", not gap, len(sales) == 5,
          renewals[-1]["status"] == "close", renewals[-1]["cap"] == expected_cap,
          sales[-1]["exit"] == stamp(73), out["cash"] == cash+terms[48]["net"])


def stopped_probe():
    # The six-hour review at 18 was busy. The stop at 23 prevents assessment.
    bars = prices()
    bars[hour(23)] = dict(open=".1100", low=".1100", close=".1100")
    return simulate(0, {0: A, 18: A}, bars, {0: original(0, 0, stop=23)})


out, sales, reviews, renewals, gap = stopped_probe()
check("prior stop before repeat", not gap, renewals[0]["status"] == "stopped",
      sales[0]["exit"] == stamp(23), reviews[3]["status"] == "busy")

if __name__ == "__main__":
    for name, n in counts.items():
        print(name, n)
    print("Total account scenarios", sum(counts.values()))
