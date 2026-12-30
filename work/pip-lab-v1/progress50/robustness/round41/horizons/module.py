"""Fixed-day sensitivity on the supplied comparisons, with independent UTC checks."""
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from itertools import product

ANCHOR = datetime(2025, 8, 1, tzinfo=timezone.utc)
RESTART = datetime(2026, 8, 1, tzinfo=timezone.utc)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
PHASES = ("00", "06", "12", "18")
FIELDS = ("picked", "peer", "diff")


def utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0) or stamp.minute or stamp.second or stamp.microsecond:
        raise ValueError("Expected a whole UTC hour")
    return stamp


def exposure(r, decision):
    start = decision + HOUR
    latest = start
    peers = r["peer_symbols"].split()
    symbols = [r["symbol"], *peers]
    if not peers or len(set(symbols)) != len(symbols) or int(r["peers"]) != len(peers):
        raise ValueError("Incomplete picked or peer set")
    for symbol in symbols:
        term = r["terms"][symbol]
        if (term["status"] != "ok" or term["symbol"] != symbol
                or utc(term["decision"]) != decision or utc(term["entry"]) != start):
            raise ValueError("Inconsistent picked or peer entry")
        exit_time = utc(term["exit"])
        if term["reason"] == "stop" and start <= exit_time < start + 24 * HOUR:
            bound = exit_time + HOUR
        elif term["reason"] == "time" and exit_time == start + 24 * HOUR:
            bound = exit_time
        else:
            raise ValueError("Invalid holding interval")
        latest = max(latest, bound)
    return start, latest


def summarize(items):
    n = len(items)
    means = {key: str(sum((r[key] for r in items), Fraction()) / n) if n else None
             for key in FIELDS}
    return dict(n=n, **means, wins=sum(r["diff"] > 0 for r in items),
                cash_wins=sum(r["picked"] > 0 for r in items))


def analyze(rows):
    keys = product(("full", "restart"), ("kucoin", "binance"), ("0", "200"),
                   PHASES, ("all", "other"))
    groups = {"|".join(k): {"0": [], "1": []} for k in keys}
    intervals, seen = {}, set()
    for r in rows:
        d = utc(r["decision"])
        phase, parity = f"{d.hour:02d}", str((d - ANCHOR).days % 2)
        restart = d >= RESTART
        if (not ANCHOR <= d < END or phase not in PHASES or r["phase"] != phase
                or r["parity"] != parity or r["restart"] != str(int(restart))):
            raise ValueError("Wrong phase, day parity or restart flag")
        feed, fee = r["feed"], r["micro"]
        if (feed, fee, d) in seen:
            raise ValueError("Duplicate decision within a fee and feed")
        seen.add((feed, fee, d))
        if r["category"] != "matched":
            if any(r[k] is not None for k in FIELDS):
                raise ValueError("Unmatched decision has comparison amounts")
            continue
        if (not all(isinstance(r[k], Fraction) for k in FIELDS)
                or r["diff"] != r["picked"] - r["peer"]):
            raise ValueError("Inexact or inconsistent decision comparison")
        intervals.setdefault((feed, fee, phase, parity), []).append(exposure(r, d))
        for w in (("full", "restart") if restart else ("full",)):
            for cohort in (("all",) if r["symbol"] == "ZEC" else ("all", "other")):
                groups["|".join((w, feed, fee, phase, cohort))][parity].append(r)
    # Every restart and non-ZEC cohort is a subset of an audited full cohort.
    for sequence in intervals.values():
        sequence.sort()
        for (begin, end), (following, _) in zip(sequence, sequence[1:]):
            if following - begin < 48 * HOUR or following <= end:
                raise ValueError("Consecutive holdings lack strict separation")
    return {key: {p: summarize(group) for p, group in parts.items()}
            for key, parts in groups.items()}
