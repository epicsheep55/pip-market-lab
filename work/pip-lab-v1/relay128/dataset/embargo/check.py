"""PIP-444. Isolate a forward UTC calendar before admitting any observations."""

DAY = 86_400


def _midnight(name, value):
    if type(value) is not int or value % DAY:
        raise ValueError(f"{name} must be integer seconds at 00:00 UTC")


def earliest(history_end, label_end, freeze, gap_days):
    """Return the first UTC midnight allowed after both exclusive ends and freeze."""
    _midnight("history_end", history_end)
    _midnight("label_end", label_end)
    if type(freeze) is not int:
        raise ValueError("freeze must be integer UTC seconds")
    if type(gap_days) is not int or gap_days < 0:
        raise ValueError("gap_days must be a nonnegative integer")
    latest = max(history_end, label_end, freeze)
    return ((latest + DAY - 1) // DAY + gap_days) * DAY


def guard(history_end, label_end, freeze, gap_days, first):
    """Reject an unaligned or premature first day. Equality is admissible."""
    _midnight("first", first)
    if first < earliest(history_end, label_end, freeze, gap_days):
        raise ValueError("first precedes the end of the embargo")
    return True


def check():
    """Run synthetic boundaries only. A calendar pass cannot prove fresh data."""
    origin = 20_000 * DAY
    cases = (
        # History end, label end, freeze, gap days, expected first day.
        (origin, origin, origin, 0, origin),
        (origin + DAY, origin, origin - 1, 2, origin + 3 * DAY),
        (origin, origin + 2 * DAY, origin + 1, 1, origin + 3 * DAY),
        (origin, origin, origin + DAY, 2, origin + 3 * DAY),
        (origin, origin, origin + 1, 0, origin + DAY),
        (origin, origin, origin + DAY - 1, 2, origin + 3 * DAY),
        (origin, origin, origin + DAY + 1, 2, origin + 4 * DAY),
    )
    refused = 0

    def reject(*args):
        nonlocal refused
        try:
            guard(*args)
        except ValueError:
            refused += 1
        else:
            raise AssertionError(f"invalid embargo accepted {args}")

    for *bounds, expected in cases:
        if earliest(*bounds) != expected:
            raise AssertionError(f"wrong first midnight for {bounds}")
        for first in (expected, expected + DAY):
            if guard(*bounds, first) is not True:
                raise AssertionError(f"eligible day refused {first}")
        for first in (expected - DAY, expected - 1, expected + 1):
            reject(*bounds, first)

    valid = [origin, origin, origin, 0, origin + 2 * DAY]
    for index, original in enumerate(valid):
        for invalid in (True, False, float(original), str(original), None):
            reject(*valid[:index], invalid, *valid[index + 1:])
    reject(origin + 1, *valid[1:])
    reject(origin, origin - 1, *valid[2:])
    reject(*valid[:3], -1, valid[4])
    return {
        "synthetic": True,
        "thresholds": len(cases),
        "accepted": 2 * len(cases),
        "rejected": refused,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(check(), sort_keys=True))
