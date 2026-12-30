"""Fixed daily appointments, original units and one return per decision."""
from decimal import Decimal, localcontext
from fractions import Fraction as F
from statistics import median


def _text(value):
    return format(Decimal(value.numerator) / value.denominator, "f")


def _observation(row):
    units, close, opening = (F(row[k]) for k in ("units", "c1", "o1"))
    if min(units, close, opening) <= 0:
        raise ValueError("Invalid units or reference price")
    delay = opening - close
    moves = {"delay": (units * delay, 100 * delay / close)}
    for hour in (1, 4, 12, 24):
        mark = row["marks"][hour]
        exit_price = F(mark["raw_exit"])
        change = exit_price - opening
        gross = units * change
        if exit_price <= 0 or gross != F(mark["gross"]):
            raise ValueError("Invalid raw exit or inconsistent gross amount")
        moves[str(hour)] = (gross, 100 * change / opening)
    return moves


def _stats(group, key, amount):
    returns = [moves[key][1] for moves in group]
    total = sum((moves[key][0] for moves in group), F(0))
    return {"n": len(group), amount: _text(total),
            "mean_pct": _text(sum(returns) / len(group)) if group else None,
            "median_pct": _text(median(returns)) if group else None}


def _case(rows):
    groups = {"all": [], "zec": [], "other": []}
    seen = set()
    for row in rows:
        if not row["decision"] or row["decision"] in seen or not row["symbol"]:
            raise ValueError("Missing or repeated decision or missing symbol")
        seen.add(row["decision"])
        moves = _observation(row)
        groups["all"].append(moves)
        groups["zec" if row["symbol"] == "ZEC" else "other"].append(moves)
    results = {}
    for label, group in groups.items():
        results[label] = _stats(group, "delay", "delay")
        results[label]["marks"] = {h: _stats(group, h, "gross") for h in ("1", "4", "12", "24")}
    return results


def analyze(cases):
    with localcontext() as context:
        context.prec = 60
        return {"|".join(case): _case(rows) for case, rows in cases.items()}
