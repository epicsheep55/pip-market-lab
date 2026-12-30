"""Joint block gains, endpoint contrasts, and serial losses on supplied sales only."""
from bisect import bisect_right
from collections import defaultdict
from decimal import Decimal as D, localcontext
from itertools import product


BLOCKS = "ABCD"
CUTS = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
        "2026-08-01T00:00Z", "2026-12-01T00:00Z")
FEEDS = ("kucoin", "binance")
PANELS = tuple(product(FEEDS, ("0", "200")))


def _blocks(rows):
    coins = [defaultdict(D) for _ in BLOCKS]
    for r in rows:
        t = r["exit"]
        i = bisect_right(CUTS, t) - 1
        if (r.get("window", "full") != "full" or not r["symbol"] or not t.endswith("Z")
                or i < 0 or i >= len(BLOCKS)):
            raise ValueError("invalid full-history sale or settlement date")
        value = D(r["credit"]) - D(r["debit"])
        if not value.is_finite() or ("net" in r and D(r["net"]) != value):
            raise ValueError("unverified sale net")
        coins[i][r["symbol"]] += value
    raw, residual, best = [], [], []
    for totals in coins:
        leader = max((k for k in sorted(totals) if totals[k] > 0), key=totals.get, default="")
        best.append(leader)
        raw.append(sum(totals.values(), D(0)))
        residual.append(sum((v for k, v in totals.items() if k != leader), D(0)))
    return dict(raw=raw, residual=residual, best=best,
                empty=[b for b, c in zip(BLOCKS, coins) if not c])


def _streak(values):
    current = longest = 0
    for v in values:
        current = current + 1 if v < 0 else 0
        longest = max(longest, current)
    return longest


def _rule(panels):
    out = {"settings": {}}
    for key, data in panels.items():
        item = dict(empty=data["empty"], best=data["best"])
        for stage in ("raw", "residual"):
            values = data[stage]
            item[stage + "_signs"] = "".join("+" if x > 0 else "-" if x < 0 else "0" for x in values)
            item[stage + "_loss_streak"] = _streak(values)
            item[stage + "_ahead"] = sum(values) > 0
        out["settings"]["|".join(key)] = item
    for stage in ("raw", "residual"):
        series = [data[stage] for data in panels.values()]
        out[stage + "_joint"] = [b for b, values in zip(BLOCKS, zip(*series)) if min(values) > 0]
        out[stage + "_all"] = sum(min(values) > 0 for values in series)
        out[stage + "_endpoint"] = sum(sum(values) > 0 for values in series)
        out[stage + "_ahead_but_inconsistent"] = out[stage + "_endpoint"] - out[stage + "_all"]
    comparisons = [(a, b) for f in FEEDS
                   for a, b in zip(panels[f, "0"]["residual"], panels[f, "200"]["residual"])]
    out["strict_fee_reversals"] = sum((a < 0 < b) or (b < 0 < a) for a, b in comparisons)
    out["fee_zero_transitions"] = sum((a == 0) != (b == 0) for a, b in comparisons)
    out["fee_flips"] = out["strict_fee_reversals"] + out["fee_zero_transitions"]
    return out


def analyze(cases):
    results = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for rule in sorted({key[0] for key in cases}):
            if {(f, m) for r, f, m in cases if r == rule} != set(PANELS):
                raise ValueError("all four feed and fee settings required for each rule")
            results[rule] = _rule({(f, m): _blocks(cases[rule, f, m]) for f, m in PANELS})
    return results
