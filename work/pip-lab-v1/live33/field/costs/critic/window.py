"""Short synthetic windows. Sparse counters omit zeros, missing cycles stay unknown."""


def _row(cycle, matched=0, half=0, other=0, marks=0):
    counts = dict(matched=matched, pair_50=half, pair_82=other, cost_veto=marks)
    return dict(cycle=cycle, row_counts={k: v for k, v in counts.items() if v})


def tests(window) -> int:
    calls = 0

    def check(rows, raw, unique, gaps, start=7, count=3):
        nonlocal calls
        calls += 1
        got = window(rows, start, count)
        expected = dict(raw=raw, unique=unique, gaps=gaps)
        if type(got) is not dict or got != expected:
            raise AssertionError((calls, expected, got))
        for key, value in expected.items():
            if type(got[key]) is not type(value) or (
                    value is not None and any(type(x) is not int for x in got[key])):
                raise AssertionError((calls, "type", key))

    # All three windows have totals (2 matched, 1 half, 1 other, 1 mark).
    # In separate cycles the mark is forced to one size or the other.
    one, zero, either = (1, 1), (0, 0), (0, 1)
    for reverse in (False, True):
        for marked_half in (0, 1):
            rows = [_row(7, 1, 1, 0, marked_half), _row(9, 1, 0, 1, 1 - marked_half)]
            required = zero if marked_half else one
            check(rows[::-1] if reverse else rows, required, required, [8])
    check([_row(7, 2, 1, 1, 1), _row(9)], either, either, [8])

    # A complete observation with an empty counter is distinct from a gap.
    check([], None, None, [7, 8, 9])
    check([_row(8)], zero, zero, [7, 9])
    check([_row(9), _row(7), _row(8)], zero, zero, [])
    check([_row(1)], zero, zero, [], start=1, count=1)
    check([_row(18, 1, 1), _row(7)], one, one, list(range(8, 18)), count=12)

    # Never transfer spare matches between cycles to disguise duplicate marks.
    check([_row(8, 2, 2, 0, 2), _row(7, 1, 1)], (1, 2), one, [9])
    check([_row(9, 1, 1, 0, 2), _row(7, 1, 1)], one, None, [8])
    check([_row(7, 3, 2, 1, 2), _row(9, 2, 2, 0, 2)], (0, 3), either, [8])

    def reject(rows, start=7, count=3):
        nonlocal calls
        try:
            window(rows, start, count)
        except ValueError:
            calls += 1
        else:
            raise AssertionError(("invalid window accepted", rows, start, count))

    reject([_row(7), _row(7)])
    reject([_row(9, 1, 1), _row(7), _row(9, 1, 1, 0, 1)])
    reject([_row(6), _row(8)])
    reject([_row(7), _row(10)])
    reject([_row(7, 1, 1, 1)])
    reject([_row(7, 4, 2, 2)])
    reject([_row(7, 0, 0, 0, 1)])
    reject([_row(7.0)])
    for rows in (None, {}, (_row(7),)):
        reject(rows)
    for start, count in ((0, 1), (True, 1), (7.0, 3), (7, 0), (7, 13), (7, True), (7, 3.0)):
        reject([], start, count)
    return calls
