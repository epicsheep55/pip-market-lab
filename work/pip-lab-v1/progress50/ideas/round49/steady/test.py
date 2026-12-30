"""PIP-395. Invented signed changes, no prices or accounts."""
from fractions import Fraction
from itertools import product


def stats(hour, i):
    peers = hour[:i] + hour[i+1:]
    weak = int(sum(x < 0 for x in peers) >= 4)
    return weak, int(weak and hour[i] > 0), int(not weak and hour[i] > 0)


def choose(day):
    assert len(day) == 24 and all(len(hour) == 7 for hour in day)
    rates = {}
    for i in range(7):
        w, a, b = map(sum, zip(*(stats(hour, i) for hour in day)))
        if 0 < w < 24:
            rates[i] = Fraction(a, w) - Fraction(b, 24-w)
    best = max(rates.values(), default=None)
    winners = [i for i in rates if rates[i] == best]
    breadth = sum(sum(coin) > 0 for coin in zip(*day))
    if breadth >= 4 and best is not None and best > 0 and len(winners) == 1:
        return winners[0]
    return None


def check(previous):
    cases = eligible = 0
    for hour in product((-1, 0, 1), repeat=7):
        for i in range(7):
            w, a, b = stats(hour, i)
            # Whenever this candidate rose, any falls must come from peers.
            assert a == int(hour.count(-1) >= 4 and hour[i] == 1)
            assert a + b == int(hour[i] == 1)
            assert w == int(hour.count(-1) - int(hour[i] < 0) >= 4)
            cases += 1
            eligible += a
    A, B = (1, -1, -1, -1, -1, -1, -1), (-1, 1, -1, -1, -1, -1, -1)
    up, flat = (1,) * 7, (0,) * 7
    other = (1, 0, 1, 1, 1, 1, 1)
    examples = [
        ([A, A, B] + [other]*21, 0, 1),  # new winner loses over the day
        ([A] + [up]*23, 0, None),  # equal rise rates
        ([A, B] + [(0, 0, 1, 1, 1, 1, 1)]*22, None, None),
        ([flat]*24, None, None),
        ([up]*24, None, None),
        ([A]*24, None, None),
        ([A] + [flat]*22 + [(0, 0, 0, 0, 0, 2, 2)], None, None),
        ([(0, 0, 0, 0, 2, 2, 2)] + [flat]*22 + [A], 0, 0),
    ]
    for day, old, new in examples:
        assert previous(*day) == old and choose(day) == new
    assert cases == 7 * 2187
    return dict(coin_hour_cases=cases, same_numerator_hits=eligible,
                synthetic_days=len(examples), differing_decisions=2)
