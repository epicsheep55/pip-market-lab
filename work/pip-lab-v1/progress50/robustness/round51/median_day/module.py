"""After-cost trade distributions, kept separate by window, feed and fee."""
from bisect import bisect_left, bisect_right
from decimal import Decimal as D, ROUND_HALF_EVEN, localcontext


def _median(ordered):
    n = len(ordered)
    if not n:
        return ""
    left, right = (n - 1) // 2, n // 2
    for i in {left, right}:
        value = ordered[i]
        if not bisect_left(ordered, value) <= i < bisect_right(ordered, value):
            raise ValueError("central rank mismatch")
    mid = (ordered[left] + ordered[right]) / 2
    if sum(v < mid for v in ordered) > n // 2 or sum(v > mid for v in ordered) > n // 2:
        raise ValueError("median does not split distribution")
    return format(mid, "f")


def _distribution(rows):
    values = []
    credits = debits = D(0)
    for r in rows:
        credit, debit = D(r["credit"]), D(r["debit"])
        net = credit - debit
        if not net.is_finite() or net != D(r["net"]):
            raise ValueError("unreconciled trade net")
        credits += credit
        debits += debit
        values.append(net)
    values.sort()
    n = len(values)
    losses = values[:bisect_left(values, 0)]
    wins = values[bisect_right(values, 0):]
    flat = values.count(0)
    positive, negative = sum(wins, D(0)), sum(losses, D(0))
    total = positive + negative
    if (n != len(wins) + len(losses) + flat or total != credits - debits
            or total != sum(D(r["net"]) for r in rows)):
        raise ValueError("signed totals or counts do not reconcile")
    mean = (total / n).quantize(D("0.000000000001"), rounding=ROUND_HALF_EVEN) if n else None
    return dict(n=n, win_n=len(wins), loss_n=len(losses), flat_n=flat,
                median=_median(values), win_median=_median(wins), loss_median=_median(losses),
                win_sum=format(positive, "f"), loss_sum=format(negative, "f"),
                mean=format(abs(mean) if mean == 0 else mean, "f") if n else "")


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join(key): _distribution(rows) for key, rows in sorted(cases.items())}
