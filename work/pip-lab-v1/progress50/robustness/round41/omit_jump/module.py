"""Omit each matched decision once, preserving its original same-time peer mean."""
from fractions import Fraction
from itertools import product


CELLS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200"),
                      ("00", "06", "12", "18"), ("all", "other")))


def _omit(group):
    n = len(group)
    result = dict(n=n, cash_positive=0, peer_positive=0, both_positive=0,
                  min_picked=None, max_picked=None, min_diff=None, max_diff=None,
                  weakest_picked=None, weakest_diff=None)
    if n < 2:
        return result
    picked = sum(t[1] for t in group)
    diff = sum(t[2] for t in group)
    for _, own, advantage in group:
        gain, lead = picked > own, diff > advantage
        result["cash_positive"] += gain
        result["peer_positive"] += lead
        result["both_positive"] += gain and lead
    # The highest removed observation leaves the lowest residual mean.
    for label, i, total in (("picked", 1, picked), ("diff", 2, diff)):
        largest = min(group, key=lambda t: (-t[i], t[0]))
        smallest = min(t[i] for t in group)
        result["min_" + label] = str((total - largest[i]) / (n - 1))
        result["max_" + label] = str((total - smallest) / (n - 1))
        result["weakest_" + label] = largest[0]
    return result


def analyze(rows):
    groups = {key: [] for key in CELLS}
    seen = set()
    for r in rows:
        feed, micro, phase = r["feed"], r["micro"], r["phase"]
        d, restart, category = r["decision"], r["restart"], r["category"]
        identity = feed, micro, d
        if (not d or identity in seen or restart not in ("0", "1")
                or ("full", feed, micro, phase, "all") not in groups):
            raise ValueError("Duplicate or invalid decision")
        seen.add(identity)
        if (category not in ("matched", "sole", "refused", "none", "blank")
                or any(r.get(k, "0") not in ("0", "") for k in ("missing", "unresolved"))):
            raise ValueError("Incomplete decision")
        own, peers, diff = r["picked"], r["peer"], r["diff"]
        if category != "matched":
            if any(x is not None for x in (own, peers, diff)):
                raise ValueError("Unmatched decision carries a comparison")
            continue
        if (not r["symbol"] or not all(isinstance(x, Fraction) for x in (own, peers, diff))
                or own - peers != diff):
            raise ValueError("Missing or inconsistent exact comparison")
        item = d, own, diff
        for window in (("full", "restart") if restart == "1" else ("full",)):
            groups[window, feed, micro, phase, "all"].append(item)
            if r["symbol"] != "ZEC":
                groups[window, feed, micro, phase, "other"].append(item)
    return {"|".join(key): _omit(values) for key, values in groups.items()}
