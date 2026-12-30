"""Strict pre-fee mark threshold for a fixed principal, in basis points."""
from fractions import Fraction


def evaluate(c):
    unit = Fraction(c["sol"], 1000)
    paid = c["principal"] * max(1, c["usdc"]) + (c["rent"] + c["entry"]) * unit
    proceeds_base = c["principal"] * min(1, c["usdc"])
    threshold = (Fraction(17, 20) * paid + c["exit"] * unit) * 10000 / proceeds_base
    # The interval is (threshold, 9700]. A nonpositive width means no room.
    # Keep min_bps even above the cap so the shortfall remains observable.
    return {
        "threshold_bps": threshold,
        "slack_bps": 9700 - threshold,
        "min_bps": threshold // 1 + 1,
        "at9700": 9700 > threshold,
        "at9650": 9650 > threshold,
        "at9600": 9600 > threshold,
    }


def tests():
    # At par with these amounts the gate needs 425,000 plus 560 times
    # the SOL price in microdollars. Each basis point is 50 microdollars.
    c = dict(principal=500000, rent=550000, entry=50000, exit=50000,
             sol=Fraction(100), usdc=Fraction(1))
    baseline = evaluate(c)
    equal = evaluate(dict(c, sol=Fraction(750, 7)))
    lower = evaluate(dict(c, sol=Fraction(5995, 56)))
    upper = evaluate(dict(c, sol=Fraction(6005, 56)))
    middle = evaluate(dict(c, sol=Fraction(2875, 28)))
    low = evaluate(dict(c, sol=Fraction(1375, 14)))
    discount = evaluate(dict(c, usdc=Fraction(999, 1000)))
    premium = evaluate(dict(c, usdc=Fraction(1001, 1000)))
    checks = {
        "par threshold": baseline["threshold_bps"] == 9620,
        "par width": baseline["slack_bps"] == 80,
        "first whole passing mark": baseline["min_bps"] == 9621,
        "50 bps fits but 100 does not": baseline["at9650"] and not baseline["at9600"],
        "equality at cap": equal["threshold_bps"] == 9700 and not equal["at9700"],
        "no integer mark at equality": equal["min_bps"] == 9701,
        "threshold one below cap": lower["threshold_bps"] == 9699 and lower["at9700"],
        "only cap fits": lower["min_bps"] == 9700 and lower["slack_bps"] == 1,
        "one above cap": upper["slack_bps"] == -1 and not upper["at9700"],
        "50 bps equality": middle["threshold_bps"] == 9650 and not middle["at9650"],
        "100 bps equality": low["threshold_bps"] == 9600 and not low["at9600"],
        "below par reduces proceeds": discount["threshold_bps"] == Fraction(9620000, 999),
        "above par raises debit": premium["threshold_bps"] == Fraction(19257, 2),
        "fractional threshold rounds up": premium["min_bps"] == 9629,
    }
    for name, passed in checks.items():
        if not passed:
            raise AssertionError(name)
    return len(checks)
