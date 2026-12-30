"""Compare the lower of two execution nets at each paired decision."""
from decimal import Decimal as D
from itertools import product


GROUPS = tuple(product(("full", "restart"), ("kucoin", "binance"),
                       ("daily", "continuation")))
FEEDS = ("kucoin", "binance")
CHARGES = ("0", "200")
ROUND_TRIP = D("0.0004")


def paired(key, books):
    records = {}
    for feed, book in zip(FEEDS, books, strict=True):
        for decision, r in book.items():
            if (r["window"], r["signal"], r["mode"], r["micro"]) != key or (
                    r["execution"] != feed or r["decision"] != decision or not r["symbol"]):
                raise ValueError("Sale metadata mismatch")
    for d in books[0].keys() & books[1].keys():
        rows = books[0][d], books[1][d]
        if rows[0]["symbol"] != rows[1]["symbol"]:
            raise ValueError("Inconsistent paired asset")
        nets = tuple(D(r["net"]) for r in rows)
        signatures = tuple((r["symbol"], r["entry"], r["exit"], r["reason"],
                            D(r["units"]), D(r["buy"]), D(r["sell"]), int(r["extended"]))
                           for r in rows)
        if not all(n.is_finite() for n in nets):
            raise ValueError("Missing net")
        records[d] = (min(nets), signatures, nets)
    return records


def analyze(cases):
    if set(cases) != {g + (m,) for g in GROUPS for m in CHARGES}:
        raise ValueError("Expected 16 window, signal, mode and charge cells")
    result = {}
    for group in GROUPS:
        a, b = (paired(group + (m,), cases[group + (m,)]) for m in CHARGES)
        only0, only200 = a.keys() - b.keys(), b.keys() - a.keys()
        identical = changed = 0
        changed_effect = D(0)
        for d in a.keys() & b.keys():
            low0, sign0, nets0 = a[d]
            low200, sign200, nets200 = b[d]
            if sign0[0][0] != sign200[0][0]:
                raise ValueError("Inconsistent asset across charges")
            if sign0 == sign200:
                if any(y - x != -ROUND_TRIP for x, y in zip(nets0, nets200)):
                    raise ValueError("Identical trade must lose exactly two added charges")
                identical += 1
            else:
                changed += 1
                changed_effect += low200 - low0
        total0 = sum((v[0] for v in a.values()), D(0))
        total200 = sum((v[0] for v in b.values()), D(0))
        fixed = -ROUND_TRIP * identical if identical else D(0)
        removed = sum((-a[d][0] for d in only0), D(0))
        added = sum((b[d][0] for d in only200), D(0))
        delta = total200 - total0
        if fixed + changed_effect + removed + added != delta:
            raise ValueError("Lower-net difference failed to reconcile")
        result["|".join(group)] = {
            "paired0": len(a), "paired200": len(b), "identical": identical,
            "changed": changed, "only0": len(only0), "only200": len(only200),
            "lower0": format(total0, "f"), "lower200": format(total200, "f"),
            "fixed": format(fixed, "f"), "changed_effect": format(changed_effect, "f"),
            "removed_effect": format(removed, "f"), "added_effect": format(added, "f"),
            "delta": format(delta, "f"),
        }
    return result
