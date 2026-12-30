"""Remove complete decisions by nominated coin, holding each peer mean fixed."""
from fractions import Fraction
from itertools import product

KEYS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200"),
                     ("00", "06", "12", "18"), ("all", "other")))
FIELDS = ("picked", "peer", "diff")


def means(count, sums, prefix=""):
    return {prefix + k: str(v / count) if count else None
            for k, v in zip(FIELDS, sums, strict=True)}


def analyze(rows):
    cells = {k: {} for k in KEYS}
    seen = set()
    for r in rows:
        feed, micro, phase, restart = r["feed"], r["micro"], r["phase"], r["restart"]
        identity = (feed, micro, r["decision"])
        if identity in seen or not r["decision"]:
            raise ValueError("Missing or repeated decision")
        seen.add(identity)
        if restart not in ("0", "1") or ("full", feed, micro, phase, "all") not in cells:
            raise ValueError("Unexpected case")
        if any(r.get(k, "0") != "0" for k in ("missing", "unresolved")):
            raise ValueError("Unresolved comparison")
        values = tuple(r[k] for k in FIELDS)
        empty = all(v is None for v in values)
        if "category" in r and ((r["category"] == "matched") == empty or r["category"] == "missing"):
            raise ValueError("Paired values do not match the source classification")
        if empty:
            continue
        if not all(isinstance(v, Fraction) for v in values) or values[0] - values[1] != values[2]:
            raise ValueError("Missing or inconsistent exact paired values")
        symbol = r["symbol"]
        if not symbol or symbol != symbol.upper():
            raise ValueError("Invalid nominee")
        windows = ("full", "restart") if restart == "1" else ("full",)
        cohorts = ("all",) if symbol == "ZEC" else ("all", "other")
        for window, cohort in product(windows, cohorts):
            group = cells[window, feed, micro, phase, cohort]
            if symbol not in group:
                group[symbol] = [0, Fraction(), Fraction(), Fraction()]
            subtotal = group[symbol]
            subtotal[0] += 1
            for i, value in enumerate(values, 1):
                subtotal[i] += value

    result = {}
    for key, group in cells.items():
        count = sum(r[0] for r in group.values())
        totals = tuple(sum((r[i] for r in group.values()), Fraction()) for i in (1, 2, 3))
        output = {}
        for symbol in sorted(group):
            removed, *excluded = group[symbol]
            n = count - removed
            kept = tuple(a - b for a, b in zip(totals, excluded))
            if kept[0] - kept[1] != kept[2] or (not n and any(kept)):
                raise ValueError("Retained amounts did not reconcile")
            output[symbol] = dict(n=n, removed=removed, **means(n, kept),
                                  **means(removed, excluded, "removed_"))
        result["|".join(key)] = output
    return result
