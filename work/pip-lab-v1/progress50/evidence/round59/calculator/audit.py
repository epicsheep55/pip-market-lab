"""PIP-425. Fictional first-match check on supplied market fields only."""

_LIMIT = 2**53 - 1
_YES = ("verified", "same_asset", "same_pool", "covered", "migration_yes",
        "rug_yes", "macro_yes")
_FLAGS = (*_YES, "veto")
_NUMBERS = ("asset", "pool", "scan", "market", "migration")
_DATA = (*_NUMBERS, "venue", *_FLAGS)
_FIELDS = frozenset(("i", *_DATA))


def _positive(n):
    return type(n) is int and 0 < n <= _LIMIT


def _shape(record, fields):
    return (type(record) is dict and all(type(k) is str for k in record)
            and record.keys() == fields)


def _fresh(row, when):
    return all(0 <= when - row[k] <= 90 for k in ("market", "migration"))


def valid(case):
    """Return whether the first scan-time match remains fresh at review."""
    if type(case) is not dict or not _positive(case.get("review")):
        return False
    review, market = case["review"], case.get("market")
    if not _shape(market, {"rows", "selected", "original_order"}):
        return False
    rows, selected = market["rows"], market["selected"]
    if (market["original_order"] is not True or type(rows) is not list
            or type(selected) is not int or not 0 <= selected < len(rows)):
        return False
    previous, first, seen = 0, None, set()
    for i, row in enumerate(rows):
        if (not _shape(row, _FIELDS) or type(row["i"]) is not int or row["i"] != i
                or not all(_positive(row[k]) for k in _NUMBERS)
                or row["asset"] == row["pool"]
                or type(row["venue"]) is not str or not row["venue"].strip()
                or not all(type(row[k]) is bool for k in _FLAGS)):
            return False
        stamp = row["scan"]
        if not previous <= stamp <= review or max(row["market"], row["migration"]) > stamp:
            return False
        previous = stamp
        identity = tuple(row[k] for k in _DATA)
        if identity in seen:
            return False
        seen.add(identity)
        if (first is None and row["venue"] == "pumpswap" and not row["veto"]
                and all(row[k] for k in _YES) and _fresh(row, stamp)):
            first = i
    # Review only the locked candidate. A subsequent match cannot replace it.
    return first == selected and _fresh(rows[first], review)
