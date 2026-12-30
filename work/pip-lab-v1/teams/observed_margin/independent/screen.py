"""Reconstruct TestPlan via sequential draws and an independent visitor calculation."""
from collections import defaultdict
from fractions import Fraction as F
from hashlib import sha256
from itertools import accumulate
from json import dumps
from math import sqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent


def draw(total):
    paths = {0: F(1)}
    for i in range(20):
        new = defaultdict(F)
        for x, weight in paths.items():
            remaining = total - x
            prob = F(remaining, 120 - i)
            if prob:
                new[x + 1] += weight * prob
            if prob < 1:
                new[x] += weight * (1 - prob)
        paths = new
    assert sum(paths.values()) == 1
    assert sum(x * w for x, w in paths.items()) == F(total * 20, 120)
    return list(accumulate(paths.get(x, F()) for x in range(21)))


def one_hour():
    cdf = [draw(k) for k in range(121)]
    alpha = F(1, 20)
    cutoff = max(i for i in range(21) if cdf[73][i] <= alpha)
    ucl = [max(k for k in range(121) if cdf[k][i] > alpha) for i in range(21)]
    for k in range(121):
        if k:
            assert all(a <= b for a, b in zip(cdf[k], cdf[k-1], strict=True))
        noncoverage = max((cdf[k][i] for i in range(21) if ucl[i] < k), default=F(0))
        assert noncoverage <= alpha
    return dict(cutoff=cutoff, one_more=float(cdf[73][cutoff + 1]), upper=ucl,
                prob_reject={k: float(cdf[k][cutoff]) for k in (20, 40, 60, 73, 90)})


def profit(saved, lost, share):
    # Charge diagnostic and implementation even for a split-traffic comparison.
    months = [-80]
    lag = 0
    for _ in range(15):
        months.append(-10 - 27 * lost * share + 62 * lag)
        lag = saved * share
    return sum(months[:12]), min(months[12:])


def check_cost():
    results = []
    for share in (F(1), F(1, 2)):
        for lost in (0, 1, 2):
            annual, mature = zip(*(profit(i, lost, share) for i in range(180)), strict=True)
            rec = dict(active_fraction=float(share), lost_per_1000=lost)
            for tag, column, target in (("year", annual, 48000), ("mature", mature, 4000)):
                rec[tag] = dict(no_gain=float(column[0]), one_saved=float(column[1]),
                                break_even=next(i for i, x in enumerate(column) if x >= 0),
                                target_required=next(i for i, x in enumerate(column) if x >= target),
                                attainable=column[120] >= target)
            results.append(rec)
    return results


def precision():
    # Enumerate outcomes of two independent opportunities to obtain Var(X1-X0).
    # Out of 5000 visitors, null expected counts are 88, 12 and 4900.
    outcomes = {27: 88, -35: 12, 0: 4900}
    paired = sum(F(a * b * (x - y) ** 2, 5000 ** 2)
                 for x, a in outcomes.items() for y, b in outcomes.items())
    assert paired == 2 * (F(88 * 27 ** 2 + 12 * 35 ** 2, 5000) - F(88 * 27 - 12 * 35, 5000) ** 2)
    return dict(variance_visitor=float(paired / 2),
                se_per_month={n: 50000 * sqrt(paired / (25000 * n)) for n in (1, 10)})


def gallino():
    n, t, r, s = 42091, 169025, 1135, 4361
    control = F(r, n)
    treatment = F(s, t)
    return dict(orders_change=(t - 4*n)*1000/(4*n), returns_change=(s-4*r)*1000/(4*n),
                without_returns_change=((t-s) - 4*(n-r))*1000/(4*n),
                rate_change_per_1000=float(1000*(treatment-control)),
                naive_se_per_1000=1000*sqrt(control*(1-control)/n + treatment*(1-treatment)/t))


def main():
    out = {"sha256": {f: sha256((HERE / f).read_bytes()).hexdigest() for f in
                      ("../TestPlan.md", "screen.py")},
           "sampling": one_hour(), "lower_cost": check_cost(), "diagnostic": precision(),
           "gallino_sensitivity": gallino()}
    content = dumps(out, indent=2)
    (HERE / "Screen.json").write_text(content + "\n", encoding="utf-8")
    print(content)


if __name__ == "__main__":
    main()
