"""PIP-444. Validate a proposed UTC window against a supplied batch ledger.

Each prior tuple is one batch's current status, including failed attempts.
This pure check cannot establish ledger completeness or reserve a window.
"""

import json

DAY = 86400
STATUSES = ("opened", "rejected", "reserved", "consumed")


def _validate(batch, first, end):
    if type(batch) is not str or not batch or batch.strip() != batch or not batch.isprintable():
        raise ValueError("Expected a nonempty batch ID without padding or control characters")
    if any(type(t) is not int or t % DAY for t in (first, end)) or first >= end:
        raise ValueError("Expected an increasing pair of UTC midnight timestamps")


def guard(batch, first, end, prior):
    """Return True for a distinct batch and disjoint [first, end) or raise ValueError."""
    _validate(batch, first, end)
    if type(prior) is not list:
        raise ValueError("Expected a list of batch records")
    names = {batch}
    windows = [(first, end)]
    for row in prior:
        if type(row) is not tuple or len(row) != 4:
            raise ValueError("Expected a four-field batch tuple")
        name, start, stop, status = row
        _validate(name, start, stop)
        if type(status) is not str or status not in STATUSES:
            raise ValueError("Invalid batch status")
        if name in names:
            raise ValueError("Reused batch ID")
        names.add(name)
        windows.append((start, stop))
    windows.sort()
    for left, right in zip(windows, windows[1:]):
        if right[0] < left[1]:
            raise ValueError("Overlapping UTC windows")
    return True


def check():
    """Exercise synthetic slots using explicit day sets as the overlap oracle."""
    day = DAY
    counts = {"accepted": 0, "blocked_overlap": 0, "blocked_reuse": 0, "blocked_malformed": 0}

    def expect(category, *args):
        try:
            answer = guard(*args)
        except ValueError:
            if category == "accepted":
                raise
        else:
            if category != "accepted" or answer is not True:
                raise AssertionError((category, args, answer))
        counts[category] += 1

    slots = [(a * day, b * day, set(range(a, b))) for a in range(6) for b in range(a + 1, 7)]
    for status in ("opened", "rejected", "reserved", "consumed"):
        for start, stop, used in slots:
            prior = [("original", start, stop, status)]
            for first, end, proposed in slots:
                category = "blocked_overlap" if used & proposed else "accepted"
                expect(category, "renamed", first, end, prior)
            expect("blocked_reuse", "original", stop, stop + day, prior)

    earlier = ("a", 0, day, "rejected")
    later = ("b", 2 * day, 3 * day, "reserved")
    expect("accepted", "new", 0, day, [])
    expect("accepted", "new", day, 2 * day, [later, earlier])
    expect("blocked_overlap", "new", 0, day, [later, earlier])
    expect("blocked_reuse", "new", 3 * day, 4 * day, [earlier, ("a", *later[1:])])
    expect("blocked_overlap", "new", 3 * day, 4 * day, [earlier, ("b", *earlier[1:])])
    for invalid in (
        ("", 0, day), (" ", 0, day), ("a ", 0, day), ("a\nb", 0, day), ([], 0, day),
        ("a", 0, 0), ("a", day, 0), ("a", 1, day), ("a", 0, day + 1),
        ("a", False, day), ("a", 0, float(day)), ("a", None, day), ("a", 0, "86400"),
    ):
        expect("blocked_malformed", *invalid, [])
        expect("blocked_malformed", "new", day, 2 * day, [(*invalid, "opened")])
    for invalid in (None, (), {}, [None], [list(earlier)], [earlier[:3]], [(*earlier, 1)],
                    [(*earlier[:3], "failed")], [(*earlier[:3], [])], [earlier, ()]):
        expect("blocked_malformed", "new", day, 2 * day, invalid)
    return {"synthetic_cases": sum(counts.values()), **counts}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
