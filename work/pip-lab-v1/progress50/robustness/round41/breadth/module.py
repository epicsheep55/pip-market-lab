"""Equal-decision means on common UTC timestamps, with original peers intact."""
from collections import defaultdict
from fractions import Fraction
from itertools import product


FEEDS = ("kucoin", "binance")
CHARGES = ("0", "200")
PHASES = ("00", "06", "12", "18")
METRICS = ("picked", "peer", "diff")


def _summary(data, dates):
    n = len(dates)
    result = {"n": n}
    for metric in METRICS:
        result[metric] = str(sum((data[d][metric] for d in dates), Fraction()) / n) if n else None
    return result


def analyze(rows):
    groups = defaultdict(dict)
    seen = set()
    for r in rows:
        feed, fee, phase, d = (r[k] for k in ("feed", "micro", "phase", "decision"))
        if (feed not in FEEDS or fee not in CHARGES or phase not in PHASES or
                d[11:13] != phase or r["restart"] not in ("0", "1")):
            raise ValueError("unexpected decision stratum")
        key = feed, fee, d
        if key in seen:
            raise ValueError("duplicate decision on one feed and charge")
        seen.add(key)
        amounts = tuple(r[m] for m in METRICS)
        if all(v is None for v in amounts):
            continue
        if (not r["symbol"] or not all(isinstance(v, Fraction) for v in amounts)
                or r["picked"] - r["peer"] != r["diff"]):
            raise ValueError("incomplete or inconsistent exact matched observation")
        for window in (("full", "restart") if r["restart"] == "1" else ("full",)):
            groups[window, feed, fee, phase, "all"][d] = r
            if r["symbol"] != "ZEC":
                groups[window, feed, fee, phase, "other"][d] = r

    result = {}
    for window, fee, phase, cohort in product(("full", "restart"), CHARGES, PHASES, ("all", "other")):
        k, b = (groups[window, feed, fee, phase, cohort] for feed in FEEDS)
        common = k.keys() & b.keys()
        same = {d for d in common if k[d]["symbol"] == b[d]["symbol"]}
        for feed, data in zip(FEEDS, (k, b)):
            key = "|".join((window, feed, fee, phase, cohort))
            result[key] = dict(common=_summary(data, common), same_pick=_summary(data, same))
    return result
