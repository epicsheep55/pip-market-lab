"""PIP-419. Compare two completed past endpoints with no funding or execution."""
from decimal import Decimal
from fractions import Fraction as F

SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
TERMS = ("minimum", "maximum", "step", "tick", "quote_min", "quote_max", "min_funds")
AMOUNTS = ("units", "buy", "sell", "debit", "credit", "net")
UP, DOWN, CAP = F(1001, 1000), F(999, 1000), F(62, 100)


def as_decimal(x):
    # Every result is an integer multiple of a finite decimal. No context rounding.
    div = x.denominator
    twos = fives = 0
    while div % 2 == 0:
        twos += 1
        div //= 2
    while div % 5 == 0:
        fives += 1
        div //= 5
    if div != 1:
        raise ValueError("Nonterminating result")
    places = max(twos, fives)
    coeff = abs(x.numerator) * 2 ** (places - twos) * 5 ** (places - fives)
    return Decimal((int(x < 0), Decimal(coeff).as_tuple().digits, -places))


def positive(v):
    return isinstance(v, Decimal) and v.is_finite() and v > 0


def guard(rule, prior, latest, micro):
    if type(micro) is not int or micro not in (0, 200):
        raise ValueError("Unknown charge")
    if not positive(prior) or not positive(latest):
        raise ValueError("Incomplete past endpoints")
    if not isinstance(rule, dict) or any(not positive(rule.get(k)) for k in TERMS):
        raise ValueError("Missing or invalid terms")
    r = {k: F(rule[k]) for k in TERMS}
    if r["minimum"] > r["maximum"] or r["quote_min"] > r["quote_max"]:
        raise ValueError("Reversed limits")
    fixed = F(micro, 1_000_000)
    tick, step = r["tick"], r["step"]
    buy = -((-F(prior) * UP) // tick) * tick
    units = ((CAP - fixed) // (buy * step * UP)) * step
    debit = units * buy * UP + fixed

    def bid(reference):
        return (reference * DOWN // tick) * tick

    def valid(price):
        return (price > 0 and price % tick == 0 and units % step == 0
                and r["minimum"] <= units <= r["maximum"]
                and max(r["quote_min"], r["min_funds"]) <= price * units <= r["quote_max"])

    if units * buy < F(42, 100) or not valid(buy) or not valid(bid(buy * F(85, 100))):
        return dict(status="buy", **dict.fromkeys(AMOUNTS, ""))
    sell = bid(F(latest))
    if not valid(sell):
        return dict(status="sell", **dict.fromkeys(AMOUNTS, ""))
    credit = units * sell * DOWN - fixed
    values = (units, buy, sell, debit, credit, credit - debit)
    return dict(status="pass" if credit > debit else "nonpositive",
                **dict(zip(AMOUNTS, map(as_decimal, values), strict=True)))


def evaluate(history, candidate, rules):
    if not isinstance(history, dict) or set(history) != set(SYMS) or candidate not in ("", *SYMS):
        raise ValueError("Invalid candidate or asset set")
    for seq in history.values():
        if not isinstance(seq, (tuple, list)) or len(seq) != 168 or not all(map(positive, seq)):
            raise ValueError("Missing or invalid hourly close")
    if not candidate:
        return dict(candidate="", base="blank", extra="blank", winner=""), []
    if not isinstance(rules, dict) or candidate not in rules:
        raise ValueError("No terms for nominee")
    prior, latest = history[candidate][-25], history[candidate][-1]
    checks = [dict(symbol=candidate, micro=m, prior=prior, latest=latest,
                   **guard(rules[candidate], prior, latest, m)) for m in (0, 200)]
    base, extra = (row["status"] for row in checks)
    winner = candidate if base == extra == "pass" else ""
    return dict(candidate=candidate, base=base, extra=extra, winner=winner), checks
