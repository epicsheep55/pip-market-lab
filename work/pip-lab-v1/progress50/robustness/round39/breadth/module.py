"""Audit restart purchase identity from the supplied sales alone."""
from datetime import datetime, timedelta
from decimal import Decimal


FEEDS = ("kucoin", "binance")
CHARGES = ("0", "200")


def _index(rows):
    cases = {(feed, micro): {} for feed in FEEDS for micro in CHARGES}
    entries = {key: set() for key in cases}
    for r in rows:
        feed = r["signal"]
        key = feed, r["micro"]
        if (key not in cases or r["window"] != "restart" or r["mode"] != "daily"
                or r["execution"] != feed or r.get("feed", feed) != feed):
            raise ValueError("unexpected source or restart case")
        decision, entry, coin = r["decision"], r["entry"], r["symbol"]
        if decision in cases[key] or entry in entries[key]:
            raise ValueError("duplicate decision or entry in one case")
        t = datetime.strptime(decision, "%Y-%m-%dT%H:%MZ")
        if (not datetime(2026, 8, 1) <= t < datetime(2026, 12, 1)
                or t.hour % 6 or t.minute or decision != t.isoformat(timespec="minutes") + "Z"
                or entry != (t + timedelta(hours=1)).isoformat(timespec="minutes") + "Z"):
            raise ValueError("invalid decision or entry hour")
        units = Decimal(r["units"])
        if not coin or not units.is_finite() or units <= 0:
            raise ValueError("missing coin or invalid units")
        cases[key][decision] = (entry, coin, units, r["pair"])
        entries[key].add(entry)
    return cases


def _compare(own, other):
    overlap = own.keys() & other.keys()
    shared = {d for d in overlap if own[d][:2] == other[d][:2]}
    for d, (_, _, _, label) in own.items():
        if label != ("shared" if d in shared else "unshared"):
            raise ValueError("incorrect shared purchase assignment")
    return dict(
        n=len(own), shared=len(shared), unshared=len(own)-len(shared),
        same_time_different_coin=sum(own[d][1] != other[d][1] for d in overlap),
        different_units=sum(own[d][2] != other[d][2] for d in shared),
        decision_overlap=len(overlap),
        entry_overlap=len({r[0] for r in own.values()} & {r[0] for r in other.values()}),
    )


def analyze(rows):
    cases = _index(rows)
    result = {}
    for micro in CHARGES:
        for feed, other in (FEEDS, FEEDS[::-1]):
            item = _compare(cases[feed, micro], cases[other, micro])
            if (item["n"], item["shared"], item["unshared"]) != (35, 27, 8):
                raise ValueError("restart coverage differs from the fixed ledger")
            result[feed + "|" + micro] = item
    return result
