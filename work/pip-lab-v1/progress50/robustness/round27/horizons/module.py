"""Count reuse of recorded purchases, holding the nomination source fixed."""
from collections import Counter
from decimal import Decimal
from itertools import product

START = "2026-08-01T00:00Z"
END = "2026-12-01T00:00Z"
PARAMETERS = tuple(product(("kucoin", "binance"), ("daily", "continuation"), ("0", "200")))
ZERO = Decimal(0)


def paired(left, right):
    """A shared decision requires both the time and the selected coin to agree."""
    rows = {}
    for t in sorted(left.keys() & right.keys()):
        if left[t]["symbol"] != right[t]["symbol"]:
            continue
        nets = Decimal(left[t]["net"]), Decimal(right[t]["net"])
        if not all(n.is_finite() for n in nets):
            raise ValueError("Unpriced sale")
        rows[t, left[t]["symbol"]] = nets
    return rows


def reuse(groups):
    counts = Counter(k for g in groups for k in g)
    two_nets = {(k, nets) for g in groups for k, nets in g.items()}
    lower = {(k, min(nets)) for g in groups for k, nets in g.items()}
    n = sum(counts.values())
    return dict(occurrences=n, distinct=len(counts), repeat_occurrences=n - len(counts),
                repeat_lower=n - len(lower), repeat_both=n - len(two_nets),
                distinct_by_frequency={str(f): v for f, v in sorted(Counter(counts.values()).items())})


def tail(rows):
    return {k: v for k, v in rows.items() if START <= k[0] < END}


def compare(a, b):
    common = a.keys() & b.keys()
    removed, added = a.keys() - b.keys(), b.keys() - a.keys()

    def total(data, keys):
        return sum((min(data[k]) for k in keys), ZERO)

    def tagged(keys):
        return [t + " " + coin for t, coin in sorted(keys)]

    before, after = total(a, a), total(b, b)
    retained = total(b, common) - total(a, common)
    changed = total(b, added) - total(a, removed)
    if after - before != retained + changed:
        raise ValueError("Unreconciled change")
    return dict(tail_n=len(a), restart_n=len(b), shared=len(common),
                same_lower=sum(min(a[k]) == min(b[k]) for k in common),
                same_both=sum(a[k] == b[k] for k in common),
                tail_only=tagged(removed), restart_only=tagged(added),
                tail_lower=format(before, "f"), restart_lower=format(after, "f"),
                restart_minus_tail=format(after - before, "f"),
                shared_delta=format(retained, "f"), set_delta=format(changed, "f"))


def analyze(cases):
    expected = {(w, *p) for w in ("full", "restart") for p in PARAMETERS}
    if set(cases) != expected:
        raise ValueError("Expected all 16 cells")
    groups = {k: paired(*cases[k]) for k in sorted(cases)}
    full, tails, restarts, rows = [], [], [], []
    for params in PARAMETERS:
        long = groups["full", *params]
        a, b = tail(long), groups["restart", *params]
        if tail(b) != b:
            raise ValueError("Restart decision outside Aug-Nov")
        full.append(long)
        tails.append(a)
        restarts.append(b)
        signal, mode, micro = params
        rows.append(dict(signal=signal, mode=mode, micro=micro, full_n=len(long), **compare(a, b)))
    all_tail, all_restart = set().union(*tails), set().union(*restarts)
    return dict(checked=len(groups), independent_evidence=False,
                all_cells=reuse(full + restarts), full=reuse(full), restart=reuse(restarts),
                tail=reuse(tails), distinct_shared=len(all_tail & all_restart),
                distinct_tail_only=len(all_tail - all_restart),
                distinct_restart_only=len(all_restart - all_tail),
                matched_repeats={name: sum(row[name] for row in rows)
                                 for name in ("shared", "same_lower", "same_both")},
                comparisons=rows)
