"""Decompose observed minus placebo net using accepted schedule frequencies."""
from collections import Counter
from decimal import Decimal, localcontext


def _amount(row):
    amount = Decimal(row["net"])
    if not amount.is_finite() or not row["symbol"] or not row["decision"]:
        raise ValueError("Missing appointment or nonfinite net")
    return amount


def analyze(rows, selected, design, frequency, n):
    if design not in ("count", "ordered") or type(n) is not int or n <= 0:
        raise ValueError("Expected a known design and positive accepted draw count")
    if len(rows) != len(frequency) or any(type(f) is not int or not 0 <= f <= n for f in frequency):
        raise ValueError("Invalid appointment frequencies")
    if sum(frequency) != n * len(selected):
        raise ValueError("Total appointments differ from observed count times draws")
    with localcontext() as ctx:
        ctx.prec = 60
        eligible, seen = {}, set()
        counts, appearances = Counter(), Counter()
        observed, weighted = Counter(), Counter()
        for row, freq in zip(rows, frequency):
            symbol, decision, net = row["symbol"], row["decision"], _amount(row)
            if decision in eligible:
                raise ValueError("Duplicate eligible decision")
            eligible[decision] = (symbol, net)
            appearances[symbol] += freq
            weighted[symbol] += freq * net
        for row in selected:
            symbol, decision, net = row["symbol"], row["decision"], _amount(row)
            if decision in seen or eligible.get(decision) != (symbol, net):
                raise ValueError("Unmatched or repeated observed decision")
            seen.add(decision)
            counts[symbol] += 1
            observed[symbol] += net
        symbols = sorted(appearances)
        counts_match = all(appearances[s] == n * counts[s] for s in symbols)
        if design == "ordered" and not counts_match:
            raise ValueError("Ordered schedule coin counts differ")
        zero = Decimal(0)
        actual = sum(observed.values(), zero)
        draws = sum(weighted.values(), zero)
        differences = {s: n * observed[s] - weighted[s] for s in symbols}
        zec = differences.get("ZEC", zero)
        other = sum((v for s, v in differences.items() if s != "ZEC"), zero)
        if zec + other != n * actual - draws:
            raise ValueError("Unreconciled attribution")

        def mean(numerator):
            return format(Decimal(numerator) / n, "f")

        # Integer appearances and dollar sums preserve exact ratios for repeating means.
        return {
            "n": n, "observed_net": format(actual, "f"), "mean_net": mean(draws),
            "zec_delta": mean(zec), "other_delta": mean(other), "counts_match": counts_match,
            "by_symbol": {
                s: {"observed_count": counts[s], "mean_count": mean(appearances[s]),
                    "appearances": appearances[s], "observed_net": format(observed[s], "f"),
                    "draw_net_sum": format(weighted[s], "f"), "mean_net": mean(weighted[s]),
                    "delta": mean(differences[s])}
                for s in symbols
            }}
