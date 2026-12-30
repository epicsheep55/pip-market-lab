"""Offline interval-flow proof on invented liquidity units. No capture or venue imports."""
from collections import Counter
from fractions import Fraction
from math import ceil, floor
import json

LIMIT = 2**128 - 1


def target(before, gross, net, direction, will_cross, max_l=LIMIT):
    """Return post-level capital or None if the active positions are impossible."""
    if not (type(before) is int and type(gross) is int and type(net) is int
            and type(direction) is int and type(will_cross) is bool
            and 1 <= before <= max_l and 0 < gross <= LIMIT
            and -(2**127) < net < 2**127 and direction in (-1, 1)
            and gross >= abs(net) and (gross-net) % 2 == 0):
        return None
    leave = (gross - direction*net) // 2
    enter = gross-leave
    if leave > before:
        return None
    after = before - leave + enter
    if after > max_l or (will_cross and after == 0):
        return None
    return after


def oracle(before, direction, max_l, max_g):
    # Construct every legal decomposition by assigning active positions to
    # persist or leave. Swapping direction swaps left/right net semantics.
    out = {}
    for stay in range(before+1):
        remove = before-stay
        for add in range(max_g+1):
            if not 0 < remove+add <= max_g or add+stay > max_l:
                continue
            sig = remove+add, direction*(add-remove)
            assert sig not in out
            out[sig] = add+stay
    return out


def run():
    count = Counter()
    for d in (-1, 1):
        for before in range(1, 13):
            valid = oracle(before, d, 24, 26)
            for gross in range(1, 27):
                for net in range(-27, 28):
                    for cross in [False, True]:
                        want = valid.get((gross, net))
                        if cross and want == 0:
                            want = None
                        got = target(before, gross, net, d, cross, max_l=24)
                        assert got == want
                        count["comparisons"] += 1
                        count["possible"] += got is not None
                        count["partial_at_zero"] += got == 0
                        after = before + d*net
                        prior_accept = (abs(net) <= gross and not (gross-net) % 2
                                        and int(cross) <= after <= 24)
                        if prior_accept and got is None:
                            count["missed_departure_" + ("cross" if cross else "partial")] += 1
                            assert gross > before+after

    for d in (-1, 1):
        assert target(100, 100, -d*100, d, False) == 0
        assert target(100, 100, -d*100, d, True) is None
        assert target(100, 102, -d*100, d, False) is None
        assert target(100, 200, 0, d, True) == 100
        assert target(100, 202, 0, d, True) is None
        assert target(LIMIT, 1, d, d, False) is None
        # Use the updated capital on the second target.
        reduced = target(100, 90, -d*90, d, True)
        assert reduced == 10
        assert target(reduced, 22, 0, d, False) is None
        assert target(100, 22, 0, d, False) == 100
        # Local conservation is independent of a position's quote amount.
        # Interior illustrative Q64 prices, deliberately unrelated to real ticks.
        q = 2**64
        capital = 10**9
        h = q
        t = q+d*(q//128)
        gross = 2*capital+2
        first = Fraction(capital * abs(h-t), q)
        second = Fraction(capital * abs(h-t) * q, h*t)
        move, receive = (first, second) if d == 1 else (second, first)
        assert ceil(move) > 0 and floor(receive) > 0
        assert target(capital, gross, 0, d, True) is None
        count["positive_amount_counterexamples"] += 1
    return dict(sorted(count.items()))


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
