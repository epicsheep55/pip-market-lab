"""Omit each UTC decision month separately, preserving original peer weights."""
from fractions import Fraction
from itertools import product


def _means(n, picked, peer):
    if not n:
        return None, None, None
    return str(picked / n), str(peer / n), str((picked - peer) / n)


def analyze(rows):
    keys = product(("full", "restart"), ("kucoin", "binance"), ("0", "200"),
                   ("00", "06", "12", "18"), ("all", "other"))
    months = {key: {} for key in keys}
    for row in rows:
        picked, peer, diff = row["picked"], row["peer"], row["diff"]
        if picked is None and peer is None and diff is None:
            continue
        if not all(isinstance(v, Fraction) for v in (picked, peer, diff)) or picked - peer != diff:
            raise ValueError("incomplete or inconsistent exact matched amounts")
        stamp, phase = row["decision"], row["phase"]
        if not stamp.endswith("Z") or stamp[11:13] != phase or row["restart"] not in ("0", "1"):
            raise ValueError("invalid UTC decision or restart flag")
        windows = ("full", "restart") if row["restart"] == "1" else ("full",)
        cohorts = ("all",) if row["symbol"] == "ZEC" else ("all", "other")
        for window, cohort in product(windows, cohorts):
            cell = months[window, row["feed"], row["micro"], phase, cohort]
            bucket = cell.setdefault(stamp[:7], [0, Fraction(0), Fraction(0)])
            bucket[0] += 1
            bucket[1] += picked
            bucket[2] += peer

    output = {}
    for key, cell in months.items():
        total = sum(n for n, _, _ in cell.values())
        p = sum(x for _, x, _ in cell.values())
        q = sum(y for _, _, y in cell.values())
        result = {}
        for month, (removed, x, y) in sorted(cell.items()):
            n = total - removed
            a, b, d = _means(n, p - x, q - y)
            ar, br, dr = _means(removed, x, y)
            result[month] = dict(n=n, removed=removed, picked=a, peer=b, diff=d,
                                 removed_picked=ar, removed_peer=br, removed_diff=dr)
        output["|".join(key)] = result
    return output
