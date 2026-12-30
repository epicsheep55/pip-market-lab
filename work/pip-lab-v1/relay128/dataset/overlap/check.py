"""PIP-444. Offline calendar isolation, with synthetic tests only."""

from itertools import combinations, product


def _intervals(rows, name):
    if type(rows) is not list or not rows:
        raise ValueError(f"{name} requires a nonempty list")
    result = []
    for index, row in enumerate(rows):
        if type(row) not in (list, tuple) or len(row) != 2:
            raise ValueError(f"{name}[{index}] requires two endpoints")
        start, end = row
        if type(start) is not int or type(end) is not int or start >= end:
            raise ValueError(f"{name}[{index}] requires increasing integer UTC seconds")
        result.append((start, end))
    return sorted(result)


def guard(candidate, exposed):
    """Require disjoint [start, end) windows against the entire exposure list.

    The caller supplies all previously inspected periods, including alias sources
    and warmups. A source name never exempts a window from calendar comparison.
    """
    proposed = _intervals(candidate, "candidate")
    history = _intervals(exposed, "exposed")
    previous_end = None
    cursor = 0
    for start, end in proposed:
        if previous_end is not None and start < previous_end:
            raise ValueError("candidate windows overlap")
        previous_end = end
        # Old periods can nest. Discard only those ending by the current start.
        while cursor < len(history) and history[cursor][1] <= start:
            cursor += 1
        if cursor < len(history) and history[cursor][0] < end:
            raise ValueError("candidate overlaps prior exposure")
    return True


def _expect(candidate, exposed, allowed, label):
    try:
        result = guard(candidate, exposed)
    except ValueError:
        if allowed:
            raise AssertionError(f"unexpected rejection in {label}") from None
    else:
        if not allowed or result is not True:
            raise AssertionError(f"unexpected acceptance or return in {label}")


def check():
    valid = {
        "touching_both_ends": ([(10, 20)], [(20, 30), (0, 10)]),
        "consecutive_days": ([[172800, 259200], (86400, 172800)], [(0, 86400)]),
        "overlapping_history": ([(21, 22)], [(0, 18), (5, 21), (6, 9), (5, 21)]),
        "separate_gaps": ([(7, 8), (1, 2)], [(2, 7), (8, 9), (0, 1)]),
    }
    invalid = {
        "candidate_duplicate": ([(1, 3), (1, 3)], [(0, 1)]),
        "candidate_nested": ([(5, 6), (1, 7)], [(0, 1)]),
        "candidate_shared_second": ([(2, 4), (1, 3)], [(0, 1)]),
        "copied_alias_dates": ([(7, 9)], [(1, 4), (7, 9)]),
        "enclosing_history": ([(10, 11)], [(2, 3), (1, 12), (4, 5)]),
        "enclosing_candidate": ([(1, 12)], [(6, 7)]),
        "left_shared_second": ([(9, 20)], [(0, 10)]),
        "right_shared_second": ([(10, 21)], [(20, 30)]),
        "late_collision": ([(1, 2), (7, 9)], [(2, 6), (8, 10)]),
    }
    for expected, cases in ((True, valid), (False, invalid)):
        for label, (new, old) in cases.items():
            _expect(new, old, expected, label)

    malformed = [
        None, [], ((1, 2),), [None], [[]], [(1,)], [(1, 2, 3)], ["12"],
        [{1: 2, 3: 4}], [(1, 1)], [(2, 1)], [(True, 2)], [(0, True)],
        [(1.0, 2)], [(1, 2.0)], [("1", 2)], [(1, None)], [(1, 2), (3, 3)],
    ]
    for index, bad in enumerate(malformed):
        _expect(bad, [(10, 11)], False, f"invalid candidate {index}")
        _expect([(10, 11)], bad, False, f"invalid history {index}")

    # Independent oracle. Materialize seconds on a bounded toy clock only.
    windows = list(combinations(range(5), 2))
    ticks = {pair: set(range(*pair)) for pair in windows}
    accepted = rejected = 0
    for a, b, x, y in product(windows, repeat=4):
        expected = ticks[a].isdisjoint(ticks[b]) and (
            ticks[a] | ticks[b]
        ).isdisjoint(ticks[x] | ticks[y])
        _expect([a, b], [x, y], expected, (a, b, x, y))
        if expected:
            accepted += 1
        else:
            rejected += 1
    return {
        "synthetic_only": True,
        "accepted_examples": list(valid),
        "rejected_examples": list(invalid),
        "malformed_rejected": 2 * len(malformed),
        "oracle_accepted": accepted,
        "oracle_rejected": rejected,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(check(), sort_keys=True, allow_nan=False))
