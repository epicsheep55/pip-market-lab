"""Joint growth across settings, using retained transactions at recorded amounts."""
from bisect import bisect_right
from decimal import Decimal as D, localcontext
from itertools import product


BLOCKS = "BCD"
DATES = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
         "2026-08-01T00:00Z", "2026-12-01T00:00Z")
SETTINGS = tuple(product(("kucoin", "binance"), ("0", "200")))
FIELDS = ("all_three", "all_three_less", "total_up", "total_less_up",
          "eligible_total_up", "eligible_total_less_up", "terminal_up", "strictly_better")


def _amounts(sales):
    total = sum((amount for _, amount in sales), D(0))
    winning = [(t, n) for t, n in sales if n > 0]
    best = min(winning, key=lambda p: (-p[1], p[0]))[1] if winning else D(0)
    return total, total - best


def _measure(rows):
    blocks = {b: [] for b in BLOCKS}
    eligible = []
    terminal = D(8)
    for r in rows:
        decision, exit_time = r["decision"], r["exit"]
        if not (DATES[0] <= decision <= r["entry"] <= exit_time < DATES[-1]):
            raise ValueError("unsupported sale dates")
        amount = D(r["credit"]) - D(r["debit"])
        if not amount.is_finite() or ("net" in r and amount != D(r["net"])):
            raise ValueError("unverified recorded amount")
        terminal += amount
        if exit_time >= DATES[1]:
            b = BLOCKS[bisect_right(DATES, exit_time) - 2]
            blocks[b].append((exit_time, amount))
            if decision >= DATES[1]:
                eligible.append((exit_time, amount))
    totals = {b: _amounts(rows) for b, rows in blocks.items()}
    total, less = _amounts([s for group in blocks.values() for s in group])
    new, new_less = _amounts(eligible)
    return dict(total=total, blocks=totals,
                all_three=all(x > 0 for x, _ in totals.values()),
                all_three_less=all(y > 0 for _, y in totals.values()),
                total_up=total > 0, total_less_up=less > 0,
                eligible_total_up=new > 0, eligible_total_less_up=new_less > 0,
                terminal_up=terminal > 8)


def _summarize(settings):
    result = {k: sum(v[k] for v in settings) for k in FIELDS}
    for index, name in enumerate(("raw", "less")):
        counts = {b: sum(s["blocks"][b][index] > 0 for s in settings) for b in BLOCKS}
        result[name + "_by_block"] = counts
        result[name + "_joint"] = [b for b in BLOCKS if counts[b] == len(SETTINGS)]
    return result


def analyze(cases, paths):
    if cases.keys() != paths.keys():
        raise ValueError("path coverage mismatch")
    out = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for rule in sorted({k[0] for k in cases}):
            if {(f, m) for r, f, m in cases if r == rule} != set(SETTINGS):
                raise ValueError("incomplete feed and fee coverage")
            records = {"control": [], "skip": []}
            for feed, micro in SETTINGS:
                key = rule, feed, micro
                paths_here = paths[key]
                if paths_here["control"] != cases[key] or paths_here["skip"] is None:
                    raise ValueError("unsupported control or omission path")
                original = _measure(cases[key])
                omitted = _measure(paths_here["skip"])
                original["strictly_better"] = False
                omitted["strictly_better"] = omitted["total"] > original["total"]
                records["control"].append(original)
                records["skip"].append(omitted)
            out[rule] = {path: _summarize(values) for path, values in records.items()}
    return out
