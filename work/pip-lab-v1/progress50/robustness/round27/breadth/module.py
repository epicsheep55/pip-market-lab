"""Purchase coverage when only the source of execution prices changes."""
from datetime import datetime, timedelta


def _stamp(value):
    parsed = datetime.strptime(value, "%Y-%m-%dT%H:%MZ")
    if parsed.isoformat(timespec="minutes") + "Z" != value:
        raise ValueError("noncanonical UTC timestamp")
    return parsed


def _purchases(case, execution, by_decision):
    seen, entries = {}, set()
    for decision, row in by_decision.items():
        if (decision != row["decision"] or decision in seen
                or execution != row["execution"]
                or case != tuple(row[k] for k in ("window", "signal", "mode", "micro"))):
            raise ValueError("duplicate or misplaced sale")
        entry, symbol = row["entry"], row["symbol"]
        if not symbol or entry in entries or _stamp(entry) != _stamp(decision) + timedelta(hours=1):
            raise ValueError("inconsistent purchase identity")
        seen[decision] = (symbol, entry)
        entries.add(entry)
    return {(d, s, e) for d, (s, e) in seen.items()}


def _days(purchases):
    return {entry[:10] for _, _, entry in purchases}


def analyze(cases):
    out = {}
    for case, (kucoin, binance) in cases.items():
        k = _purchases(case, "kucoin", kucoin)
        b = _purchases(case, "binance", binance)
        pairs = k & b
        if len(pairs) != len(kucoin.keys() & binance.keys()):
            raise ValueError("same signal and decision have conflicting purchases")
        shared_days = _days(k) & _days(b)
        paired_days = _days(pairs)
        out["|".join(case)] = dict(
            funded_union=len(k | b), paired=len(pairs), kucoin_only=len(k - b),
            binance_only=len(b - k), singletons=len(k ^ b),
            entry_days_union=len(_days(k | b)), entry_days_intersection=len(shared_days),
            paired_entry_days=len(paired_days), same_day_without_pair=len(shared_days - paired_days),
        )
    return out
