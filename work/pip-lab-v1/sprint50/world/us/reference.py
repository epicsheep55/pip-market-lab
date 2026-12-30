"""PIP-571 fictional, in-memory comparison only. No file or market inputs.

Each tuple contains country, venue, symbol, instrument_id, day, issue_id,
share_class, currency, raw_unit. Class labels are fictional test assumptions.
The Israeli venue identifier is historical and its continuity is assumed here.
"""

_US_ISSUES = frozenset(("BBG0TST00013", "BBG0TST00022"))
_DAYS = {
    "US": ("2026-12-31", "2027-01-04"),
    "IL": ("2026-12-31", "2027-01-01"),
}
_CLASSES = {
    ("US", "XNAS", "AAPL", "sec:cik:0000320193"): "common",
    ("US", "XNAS", "TSEM", "sec:cik:0000928876"): "ordinary",
    ("IL", "XTAE", "TSEM", "BBG000N5LQS1"): "ordinary",
}


def _checked(rows):
    if type(rows) not in (list, tuple) or len(rows) not in (2, 4, 6):
        return None
    seen, assignments, owners = set(), {}, {}
    for row in rows:
        if type(row) is not tuple or len(row) != 9 or any(type(x) is not str for x in row):
            return None
        key = row[:4]
        country, _, _, instrument = key
        day, issue, share_class, currency, unit = row[4:]
        if _CLASSES.get(key) != share_class or day not in _DAYS[country]:
            return None
        if country == "US":
            if issue not in _US_ISSUES or (currency, unit) != ("USD", "major"):
                return None
        elif issue != instrument or currency != "ILS" or unit not in ("major", "agorot"):
            return None
        if (key, day) in seen or owners.setdefault(issue, key) != key:
            return None
        if assignments.setdefault(key, row[5:]) != row[5:]:
            return None
        seen.add((key, day))
    # Each listing permits only two dates and each date occurs at most once.
    return assignments if len(seen) == 2 * len(assignments) else None


def matches(actual, independent) -> bool:
    """Compare separate lists or tuples, ignoring order, for a complete subset.

    A distinct container cannot prove independent preparation. Shared incorrect
    assignments, a shared IL unit error or a jointly omitted listing can match.
    """
    if actual is independent:
        return False
    expected = _checked(independent)
    return expected is not None and _checked(actual) == expected


if __name__ == "__main__":
    prefix = ("US", "XNAS", "AAPL", "sec:cik:0000320193")
    terms = ("BBG0TST00013", "common", "USD", "major")
    reported = [prefix + (day,) + terms for day in _DAYS["US"]]
    reference = [
        ("US", "XNAS", "AAPL", "sec:cik:0000320193", "2027-01-04",
         "BBG0TST00013", "common", "USD", "major"),
        ("US", "XNAS", "AAPL", "sec:cik:0000320193", "2026-12-31",
         "BBG0TST00013", "common", "USD", "major"),
    ]
    assert matches(reported, reference)
    assert not matches(reported, reported)
    assert not matches([reported[0]] * 2, reference)
    assert not matches([r[:5] + ("BBG0TST00022",) + r[6:] for r in reported], reference)
