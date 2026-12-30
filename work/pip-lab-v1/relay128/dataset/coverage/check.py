"""PIP-444. Check daily key coverage against an independently fixed manifest.

No prices, clocks or files are consulted. This checks calendar membership only.
It cannot establish freshness, source independence or intraday completeness.
"""

DAY = 86_400
MAX_CELLS = 1_000_000
MAX_LABEL = 256


def _midnight(value):
    if (type(value) is not int or not -(1 << 63) <= value < (1 << 63)
            or value % DAY):
        raise ValueError("expected UTC midnight in signed 64-bit seconds")


def _label(value):
    if type(value) is not str or len(value) > MAX_LABEL or not value.strip():
        raise ValueError("expected nonblank label of at most 256 characters")
    return value


def _index(values):
    positions = {}
    for position, value in enumerate(values):
        if _label(value) in positions:
            raise ValueError("repeated manifest label")
        positions[value] = position
    return positions


def guard(first, end, feeds, assets, keys):
    """Require exactly one key per feed, asset and UTC day in [first, end)."""
    _midnight(first)
    _midnight(end)
    if end <= first:
        raise ValueError("empty or reversed interval")
    if any(type(v) is not list or not v for v in (feeds, assets, keys)):
        raise ValueError("expected nonempty lists")
    days = (end - first) // DAY
    count = len(feeds) * len(assets) * days
    if count > MAX_CELLS or count != len(keys):
        raise ValueError("grid exceeds capacity or has wrong row count")
    # Index only after checking dimensions. Never expand the Cartesian product.
    fi, ai = _index(feeds), _index(assets)
    seen = bytearray(count)
    for row in keys:
        if type(row) is not tuple or len(row) != 3:
            raise ValueError("expected a three-part tuple")
        feed, asset, second = row
        _midnight(second)
        if _label(feed) not in fi or _label(asset) not in ai:
            raise ValueError("unknown feed or asset")
        if not first <= second < end:
            raise ValueError("day outside interval")
        slot = (fi[feed] * len(ai) + ai[asset]) * days + (second - first) // DAY
        if seen[slot]:
            raise ValueError("duplicate day for feed and asset")
        seen[slot] = 1
    # Exactly count unique rows in a domain of count slots proves coverage.
    return True


def check():
    """Exercise supported inputs and fail closed on any unexpected decision."""
    feeds, assets = ["A", "B"], ["x", "y"]
    end = 3 * DAY
    rows = [(f, a, t) for t in (0, DAY, 2 * DAY) for f in feeds for a in assets]
    valid = [
        (0, end, feeds, assets, rows),
        (0, end, feeds[::-1], assets, rows[::-1]),
        (0, DAY, ["A"], ["x"], rows[:1]),
        (-DAY, 0, ["A"], ["x"], [("A", "x", -DAY)]),
    ]
    for case in valid:
        if guard(*case) is not True:
            raise AssertionError("complete grid rejected")

    failures = {}
    def reject(name, keys=rows, start=0, stop=end, sources=feeds, names=assets):
        try:
            guard(start, stop, sources, names, keys)
        except ValueError:
            failures[name] = True
            return
        raise AssertionError("invalid grid passed: " + name)

    reject("absent_all", [])
    reject("absent_feed", [r for r in rows if r[0] != "A"])
    reject("absent_asset", [r for r in rows if r[1] != "x"])
    reject("absent_day_both_feeds", [r for r in rows if r[2] != DAY])
    reject("absent_asset_day_both_feeds", [r for r in rows if r[1:] != ("x", DAY)])
    reject("absent_pair", [r for r in rows if r[:2] != ("A", "x")])
    reject("missing_first", rows[1:])
    reject("missing_last", rows[:-1])
    reject("extra_duplicate", rows + rows[:1])
    for name, row in [
        ("duplicate_replaces_missing", rows[-1]), ("foreign_feed", ("C", "x", 0)),
        ("foreign_asset", ("A", "z", 0)), ("exclusive_end", ("A", "x", end)),
        ("before_start", ("A", "x", -DAY)), ("intraday", ("A", "x", 1)),
        ("bool_time", ("A", "x", False)), ("float_time", ("A", "x", 0.0)),
        ("nontext", ([], "x", 0)), ("short_row", ("A", "x")),
        ("long_row", ("A", "x", 0, None)), ("list_row", list(rows[0])),
    ]:
        reject(name, [row] + rows[1:])
    reject("tuple_keys", tuple(rows))
    reject("tuple_feeds", sources=tuple(feeds))
    reject("missing_manifest", names=[])
    reject("duplicate_feed", sources=["A", "A"])
    reject("duplicate_asset", names=["x", "x"])
    reject("invalid_asset", names=[None, "y"])
    reject("empty_feed", sources=["", "B"])
    reject("blank_asset", names=[" ", "y"])
    reject("long_label", names=["x" * (MAX_LABEL + 1), "y"])
    reject("bool_start", start=False)
    reject("float_end", stop=float(end))
    reject("offset_start", start=1)
    reject("offset_end", stop=end + 1)
    reject("zero_days", stop=0)
    reject("reversed", start=end, stop=0)
    reject("oversize_span", stop=(MAX_CELLS + 1) * DAY)
    reject("oversize_timestamp", stop=(1 << 64) * DAY)
    return {"complete_cases": len(valid), "rejected_cases": len(failures),
            "rejections": list(failures), "max_cells": MAX_CELLS}


if __name__ == "__main__":
    import json
    print(json.dumps(check(), sort_keys=True))
