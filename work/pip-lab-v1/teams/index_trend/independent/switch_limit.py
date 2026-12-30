"""Check the ceiling on complete monthly SPY holding episodes, without prices."""
from itertools import product
import json


def trips(seq):
    prev = 0
    total = 0
    for target in seq + (0,):
        if prev and not target:
            total += 1
        prev = target
    return total


def verify():
    flat, invested = 0, -10000
    witnesses = {}
    for months in range(601):
        bound = (months + 1) // 2
        witness = tuple(1 - k % 2 for k in range(months))
        assert trips(witness) == bound == max(flat, invested + 1)
        if months <= 16:
            assert max(map(trips, product((0, 1), repeat=months))) == bound
        if months in (0, 1, 12, 120, 198, 199, 200, 600):
            witnesses[months] = bound
        flat, invested = max(flat, invested+1), max(invested, flat)
    print(json.dumps(dict(exhaustive_histories=2**17-1, horizons=601, examples=witnesses),sort_keys=True))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError("enable assertions")
    verify()
