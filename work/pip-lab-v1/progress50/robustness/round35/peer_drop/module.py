"""Use the same decisions and each original debit at all four horizons."""
from decimal import Decimal, localcontext
from fractions import Fraction
from statistics import median


def _text(value):
    return format(Decimal(value.numerator) / value.denominator, "f")


def _values(row, hour):
    mark = row["marks"][hour]
    debit = Fraction(row["debit"])
    net, gross = Fraction(mark["net"]), Fraction(mark["gross"])
    if debit <= 0 or Fraction(mark["credit"]) - debit != net:
        raise ValueError("Invalid purchase debit or interim proceeds")
    if hour == 24 and any(Fraction(mark[k]) != Fraction(row[k]) for k in ("credit", "net", "gross")):
        raise ValueError("Final proceeds differ from the recorded daily sale")
    return net, gross, 100 * net / debit


def _summary(values):
    size = len(values)
    net = [v[0] for v in values]
    pct = [v[2] for v in values]
    total = sum(net, Fraction(0))
    raw = sum((v[1] for v in values), Fraction(0))
    return {
        "n": size, "wins": sum(v > 0 for v in net),
        "net": _text(total), "gross": _text(raw),
        "mean": _text(total / size) if size else None,
        "median": _text(median(net)) if size else None,
        "mean_pct": _text(sum(pct) / size) if size else None,
        "median_pct": _text(median(pct)) if size else None,
    }


def _case(rows):
    if len({r["decision"] for r in rows}) != len(rows) or any(
            not r["decision"] or not r["symbol"] for r in rows):
        raise ValueError("Repeated decision or missing identity")
    split = ["zec" if r["symbol"] == "ZEC" else "other" for r in rows]
    results = {}
    for hour in (1, 4, 12, 24):
        values = [_values(row, hour) for row in rows]
        groups = {"all": values, "zec": [], "other": []}
        for label, value in zip(split, values, strict=True):
            groups[label].append(value)
        stats = {label: _summary(group) for label, group in groups.items()}
        for field in ("n", "wins", "net", "gross"):
            if Fraction(stats["all"][field]) != Fraction(stats["zec"][field]) + Fraction(stats["other"][field]):
                raise ValueError("Cohorts fail to reconcile on " + field)
        results[str(hour)] = stats
    return results


def analyze(cases):
    with localcontext() as context:
        context.prec = 60
        return {"|".join(case): _case(rows) for case, rows in cases.items()}
