"""Raw delay versus the first holding hour, including preserved earlier stops."""
from decimal import Decimal


def _positive(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or amount <= 0:
        raise ValueError("invalid price or lot")
    return amount


def _sign(change):
    return "up" if change > 0 else "down" if change < 0 else "flat"


def _summarize(moves):
    labels = ("up", "flat", "down")
    table = {(a, b): [0, Decimal(0), Decimal(0)] for a in labels for b in labels}
    positive = erased = recovered = Decimal(0)
    fully_erased = 0
    for delay, holding in moves:
        point = table[_sign(delay), _sign(holding)]
        point[0] += 1
        point[1] += delay
        point[2] += holding
        if delay > 0:
            positive += delay
            erased += min(delay, max(0, -holding))
            fully_erased += int(-holding >= delay)
        elif holding > 0:
            recovered += min(-delay, holding)

    def totals(*cells):
        return dict(n=sum(table[c][0] for c in cells),
                    delay=str(sum(table[c][1] for c in cells)),
                    holding=str(sum(table[c][2] for c in cells)))

    forward = totals(("up", "down"), ("up", "flat"))
    reverse = totals(("down", "up"), ("flat", "up"))
    matrix = {f"{a}_to_{b}": totals((a, b)) for a, b in table}
    return dict(n=len(moves), forward=forward["n"], reverse=reverse["n"],
                forward_dollars=forward, reverse_dollars=reverse,
                positive_delay=str(positive), erased=str(erased), fully_erased=fully_erased,
                recovered=str(recovered), matrix=matrix)


def analyze(cases):
    results = {}
    for case, rows in sorted(cases.items()):
        groups = {"all": [], "zec": [], "other": []}
        for r in rows:
            if not r["symbol"]:
                raise ValueError("missing symbol")
            units = _positive(r["units"])
            previous = _positive(r["c1"])
            entry = _positive(r["o1"])
            sale = _positive(r["marks"][1]["raw_exit"])
            changes = ((entry - previous) * units, (sale - entry) * units)
            groups["all"].append(changes)
            groups["zec" if r["symbol"] == "ZEC" else "other"].append(changes)
        results["|".join(case)] = {key: _summarize(v) for key, v in groups.items()}
    return results
