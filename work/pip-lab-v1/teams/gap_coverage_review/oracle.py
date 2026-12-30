"""Synthetic PIP-91 reference. Inputs are trimmed, retained public-style fields, never logs."""
from collections import Counter
from fractions import Fraction


GROUPS = ("approved", "risk", "quoted")
WINDOWS = {"quarter": (900, 1800), "late": (2700, 3300)}


def number(value):
    return Fraction(str(value))


def starts(records, role, start, veto):
    def eligible(x):
        return {
            "approved": x["approved"],
            "risk": len(x["yes"]) >= 7 and set(veto).issubset(x["yes"]),
            "quoted": x["lot"] is not None,
        }[role]

    entries = [x for x in records if 0 <= number(x["at"]) - start < 3600 and eligible(x)]
    return min(entries, key=lambda x: (number(x["at"]), x["cycle"]), default=None)


def coverage(hist, base, test, lo, hi):
    """First failure among independent predicates, including a no-visit category."""
    if test is None:
        return "absent"
    p = base["lot"] or {}
    q = test["lot"] or {}
    failures = [
        ("anchor_history", not base["clean"]),
        ("anchor_tie", hist[number(base["at"])] != 1),
        ("anchor_quote", base["quote_kind"] != "bound" or not p),
        ("anchor_scale", p.get("scale") is None),
        ("later_tie", hist[number(test["at"])] != 1),
        ("cycle", test["cycle"] <= base["cycle"]),
        ("later_history", not test["clean"]),
        ("later_quote", test["quote_kind"] != "bound" or not q),
        ("unordered", bool(q) and number(q["buy"]) <= number(base["at"])),
        ("later_scale", q.get("scale") is None or p.get("scale") != q.get("scale")),
        ("larger", q.get("units", 0) > p.get("units", 0)),
        ("smaller", q.get("units", 0) < p.get("units", 0)),
        ("sale_time", bool(q) and not lo <= number(q["sale"]) - number(base["at"]) <= hi),
    ]
    return next((name for name, failed in failures if failed), "exact")


def parent(hist, base, first):
    """PIP-62 first comparison, including its less restrictive binding rules."""
    p, q = base["lot"], None if first is None else first["lot"]
    if not base["clean"]:
        return "anchor_history"
    if p is None:
        return "anchor_quote"
    if hist[number(base["at"])] > 1:
        return "anchor_tie"
    if first is None:
        return "absent"
    if hist[number(first["at"])] > 1:
        return "later_tie"
    if first["cycle"] <= base["cycle"]:
        return "cycle"
    if not first["clean"]:
        return "later_history"
    if q is None:
        return "later_quote"
    if number(q["buy"]) <= number(base["at"]):
        return "unordered"
    if None not in (p.get("scale"), q.get("scale")) and q["scale"] != p["scale"]:
        return "scale_mismatch"
    if q["units"] > p["units"]:
        return "larger"
    size = "same" if q["units"] == p["units"] else "smaller"
    cost = p["entry"] * max(number(p["price"]), 1) + number(p["cost"]) + number(q["cost"])
    if not 420000 <= p["entry"] <= 800000 or cost > 800000:
        return size + "_outside"
    bound = "assumed" if p["par"] or q["par"] else "bound"
    net = min(number(q["price"]), 1) * q["proceeds"]
    return "_".join((size, bound, "covers" if net > cost else "unproven"))


def expect(pools, roles, group, start, lo, hi):
    counters = {k: Counter() for k in ("original", "missing", "first", "visits", "availability")}
    n = recovered = 0
    for pool, records in pools.items():
        assert all(x["pool"] == pool for x in records)
        base = starts(records, group, start, roles.VETOES)
        if base is None:
            continue
        n += 1
        counts = Counter(number(x["at"]) for x in records)
        checks = sorted((x for x in records if lo <= number(x["at"]) - number(base["at"]) <= hi),
                        key=lambda x: (number(x["at"]), x["cycle"]))
        first = checks[0] if checks else None
        outcome = parent(counts, base, first)
        flags = [coverage(counts, base, x, lo, hi) for x in checks]
        earliest = flags[0] if flags else "absent"
        selected = "first" if earliest == "exact" else "later_only" if "exact" in flags else "none"
        counters["original"][outcome] += 1
        counters["first"][earliest] += 1
        counters["visits"].update(flags)
        counters["availability"][selected] += 1
        if outcome == "later_quote":
            counters["missing"][first["quote_state"]] += 1
            recovered += selected == "later_only"
    return dict(n=n, rescued=recovered, **{k: dict(d) for k, d in counters.items()})
