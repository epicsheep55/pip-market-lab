"""PIP-388 design checks using invented changes only. No prices, files or scoring."""
from itertools import product


def synthetic(*moves):
    assert len(moves) <= 24 and all(len(m) == 7 for m in moves)
    changes = [(0,) * 7] * (24 - len(moves)) + list(moves)
    up = sum(sum(series) > 0 for series in zip(*changes))
    points = [0] * 7
    for move in changes:
        if sum(x < 0 for x in move) >= 4:
            for i, x in enumerate(move):
                points[i] += x > 0
    highest = max(points)
    return points.index(highest) if up >= 4 and highest and points.count(highest) == 1 else None


def overlap(a, b):
    shared, union = len(a & b), len(a | b)
    if not union:
        raise ValueError("No evidence in two blank schedules")
    return dict(shared=shared, union=union, near=20 * shared >= 19 * union, exact=a == b)


def stop(prior):
    return any(match["near"] for match in prior)


def check():
    total = accepted = 0
    for signs in product((-1, 0, 1), repeat=7):
        expected = signs.index(1) if signs.count(-1) >= 4 and signs.count(1) == 1 else None
        assert synthetic(signs, (2,) * 7) == expected
        accepted += expected is not None
        total += 1
    assert (total, accepted) == (2187, 154)
    drop = (-1, -1, -1, -1, 1, 0, 0)
    other = (-1, -1, -1, -1, 0, 1, 0)
    fixtures = [
        ((), None),
        (((1,) * 7,), None),
        ((drop, (2, 2, 2, 0, -1, 0, 0)), None),  # only three daily gains
        ((drop, (2, 2, 2, 2, -2, 0, 0)), 4),  # winner down for day
        (((2,) * 7, drop), 4),  # latest transition
        ((drop, (2,) * 7) + ((0,) * 7,) * 22, 4),  # oldest transition
        ((drop, other, (4,) * 7), None),
        ((drop, other, drop, (4,) * 7), 4),
        (((-1, -1, -1, 0, 1, 0, 0), (2,) * 7), None),
    ]
    for moves, result in fixtures:
        assert synthetic(*moves) == result
    assert stop([overlap(set(range(19)), set(range(20)))])
    assert not stop([overlap(set(range(18)), set(range(20)))])
    assert stop([overlap({1}, {1})])
    try:
        overlap(set(), set())
    except ValueError:
        pass
    else:
        raise AssertionError("blank comparison returned a score")
    return dict(hour_patterns=total, unique_hour_winners=accepted,
                daily_and_time_fixtures=len(fixtures), overlap_boundaries=4)


if __name__ == "__main__":
    print(check())
