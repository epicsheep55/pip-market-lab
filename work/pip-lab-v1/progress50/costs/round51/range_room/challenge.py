"""Only invented six-hour nominations, hourly bars and rules. No file inputs."""
from datetime import datetime, timedelta
from decimal import Decimal as D


def _hour(offset):
    return (datetime(2025, 8, 1) + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:00Z")


def _bar(price=".50", low=None):
    return dict(open=D(price), low=D(price if low is None else low), close=D(price))


def _key(hour, symbol="BTC"):
    return "kucoin", symbol, _hour(hour)


def _case(end=36, picks=None, fee=600):
    if picks is None:
        picks = {0: "BTC"}
    choices = {("kucoin", _hour(h)): picks.get(h, "") for h in range(0, end, 6)}
    rule = dict(minimum="1", maximum="10000", step="1", tick=".001", min_funds=".01",
                quote_min=".01", quote_max="100", quote_step=".1")
    rules = {s: {k: D(v) for k, v in rule.items()} for s in ("BTC", "ETH")}
    bars = {_key(h, s): _bar() for s in rules for h in range(-1, end)}
    return dict(window="full", feed="kucoin", micro=fee, choices=choices, bars=bars,
                rules=rules, end=_hour(end))


def tests(replay):
    count = 0

    def run(c, name):
        nonlocal count
        try:
            result = replay(c["window"], c["feed"], c["micro"], c["choices"],
                            c["bars"], c["rules"], c["end"])
        except Exception as exc:
            raise AssertionError(("synthetic replay raised", name)) from exc
        count += 1
        return result

    def check(condition, label):
        if not condition:
            raise AssertionError(label)

    def statuses(reviews):
        return [r["status"] for r in reviews]

    # No observation is required for a blank or a choice exactly at the cutoff.
    c = _case(25)
    c["bars"].clear()
    account, reviews, sales = run(c, "end equality")
    check(statuses(reviews) == ["late", "blank", "blank", "blank", "blank"]
          and not sales and account["cash"] == D(8), "late or blank needs no price")

    # The sale-hour low cannot trigger a stop. Blanks outrank occupation,
    # and occupation outranks the late test. Proceeds become usable only later.
    c = _case(36, {0: "BTC", 12: "ETH", 18: "BTC", 24: "ETH", 30: "BTC"})
    c["bars"][_key(25)] = _bar(".50", ".01")
    account, reviews, sales = run(c, "review precedence and cash")
    check(statuses(reviews) == ["bought", "blank", "busy", "busy", "busy", "late"],
          "review precedence")
    check([r["available"] for r in reviews] == [D(8)] + [D("7.497899")] * 4 + [D("7.995800")],
          "credited a future sale or withheld a settled one")
    check(all(r["cap"] in ("", None) for r in reviews[1:]), "spurious cap")
    check(len(sales) == 1 and sales[0]["reason"] == "time" and sales[0]["exit"] == _hour(25)
          and sales[0]["debit"] == D(".502101") and sales[0]["credit"] == D(".497901")
          and sales[0]["gross"] == D(0) and account["cash"] == D("7.995800"),
          "fixed charges or time exit")

    for h in (1, 6, 24):
        c = _case(42, {0: "BTC", 6: "ETH"} if h == 6 else {0: "BTC"})
        c["bars"][_key(h)] = _bar(".50", ".42585")  # exact 85% of .501
        account, reviews, sales = run(c, f"threshold touch at hour {h}")
        check(len(sales) == 1 and sales[0]["exit"] == _hour(h) and sales[0]["reason"] == "stop"
              and sales[0]["sell"] == D(".425") and account["stops"] == 1,
              ("inclusive stop or holding endpoints", h))
        if h == 6:
            check(reviews[1]["status"] == "busy" and reviews[1]["available"] == D("7.497899"),
                  "exit hour cannot supply early proceeds")

    # Change the affordable quantity in each direction at D+1.
    for prior, opening, units, debit in ((".30", ".50", 1, ".502101"),
                                         (".50", ".30", 2, ".603202")):
        c = _case()
        c["bars"][_key(-1)] = _bar(prior)
        c["bars"][_key(1)] = _bar(opening)
        _, _, sales = run(c, f"resize at {opening}")
        check(len(sales) == 1 and sales[0]["units"] == D(units) and sales[0]["debit"] == D(debit),
              "actual lot must use the opening")

    # The alternative ETH price remains eligible. No replacement is allowed.
    for h, status in ((-1, "close"), (1, "open")):
        c = _case()
        c["bars"][_key(h)] = _bar(".40")  # one step below the principal floor
        account, reviews, sales = run(c, "failed " + status)
        check(not sales and reviews[0]["status"] == status and reviews[0]["symbol"] == "BTC"
              and account["cash"] == D(8) and account["refused_" + status] == 1,
              "ineligible nomination replaced")

    c = _case()
    c["rules"]["BTC"]["min_funds"] = D(".43")
    account, reviews, sales = run(c, "stress test")
    check(not sales and reviews[0]["status"] == "close" and account["cash"] == D(8),
          "stressed .425 cannot cover .43")

    # The larger charge still permits some purchases, and changes others.
    c = _case(fee=30_000)
    account, _, sales = run(c, "eligible extreme fee")
    check(len(sales) == 1 and sales[0]["debit"] == D(".531501")
          and sales[0]["credit"] == D(".468501") and account["cash"] == D("7.937000"),
          "extreme fixed charge once per side")
    c = _case(fee=30_000)
    c["bars"][_key(-1)] = _bar(".30")
    _, reviews, sales = run(c, "extreme fee shrinks lot")
    check(not sales and reviews[0]["status"] == "close", "fee must be reserved before sizing")

    # Five gap stops each cost .572171 - .028371 = .543800. Cash then
    # limits the next two nominations to .5281, below the nominal .62.
    c = _case(66, {h: "BTC" for h in range(0, 37, 6)})
    for h in range(0, 31, 6):
        c["bars"][_key(h - 1)] = _bar(".57")
        c["bars"][_key(h + 1)] = _bar(".57")
        c["bars"][_key(h + 2)] = _bar(".03")
    account, reviews, sales = run(c, "cash cap after repeated gap stops")
    check(statuses(reviews)[:7] == ["bought"] * 5 + ["close", "bought"],
          "shrinking settled cash was ignored")
    check(len(sales) == 6 and account["stops"] == 5 and sales[4]["cap"] == D(".58248")
          and sales[4]["settled"] == D("5.281") and sales[5]["cap"] == D(".5281")
          and account["cash"] == D("5.2768"), "wrong stop gap, cap or settlement")

    # Later valid observations cannot repair an earlier missing observation.
    for h in (-1, 1, 2, 13, 24, 25):
        c = _case(66, {0: "BTC", 30: "ETH"})
        del c["bars"][_key(h)]
        account, reviews, sales = run(c, f"missing hour {h}")
        paid = h > 1
        status = "unresolved" if paid else "missing"
        debit = D(".502101") if paid else D(0)
        check(not sales and statuses(reviews) == [status] and account["cash"] is None
              and account[status] == 1 and account["outstanding_debit"] == debit
              and account["remaining_cash"] == D(8) - debit,
              ("missing price erased funding or did not halt", h))

    # Retain an earlier sale and do not credit the unobserved second exit.
    c = _case(96, {0: "BTC", 30: "ETH", 60: "BTC"})
    del c["bars"][_key(55, "ETH")]
    account, reviews, sales = run(c, "partial ledger with an unpaid exit")
    check(len(sales) == 1 and sales[0]["settled"] == D("7.9958")
          and reviews[-1]["decision"] == _hour(30) and reviews[-1]["status"] == "unresolved"
          and account["cash"] is None and account["remaining_cash"] == D("7.493699")
          and account["outstanding_debit"] == D(".502101"),
          "partial ledger must retain exactly one unresolved debit")
    return count
