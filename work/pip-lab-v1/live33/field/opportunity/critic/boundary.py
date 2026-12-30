"""Counts alone, with one review per market per cycle and unrestricted reuse."""
from fractions import Fraction
from itertools import combinations, pairwise, product
import json


def bounds(sizes):
    values = tuple(sizes)
    observed = [n for n in values if n is not None]
    if any(type(n) is not int or n < 0 for n in observed):
        raise ValueError("Invalid observed count")
    upper = sum(min(a, b) for a, b in pairwise(values) if a is not None and b is not None)
    return dict(distinct=[max(observed, default=0), sum(observed)],
                adjacent_overlaps=[0, upper], observed_rows=sum(observed),
                observed_cycles=len(observed), missing_cycles=len(values) - len(observed))


def exhaustive(sizes):
    # Finite synthetic ranks used in memory only, enough for total separation.
    total = sum(n for n in sizes if n is not None)
    choices = [(None,) if n is None else tuple(map(frozenset, combinations(range(total), n)))
               for n in sizes]
    distinct, overlap = set(), set()
    for history in product(*choices):
        distinct.add(len(set().union(*(s for s in history if s is not None))))
        overlap.add(sum(len(a & b) for a, b in pairwise(history) if a is not None and b is not None))
    return distinct, overlap


def verify():
    tested = 0
    for sizes in product((None, 0, 1, 2), repeat=3):
        answer = bounds(sizes)
        union, overlap = exhaustive(sizes)
        lo, hi = answer["distinct"]
        assert union == set(range(lo, hi + 1))
        assert [min(overlap), max(overlap)] == answer["adjacent_overlaps"]
        tested += 1
    assert tested == 64
    assert bounds([3, None, 3]) == dict(distinct=[3, 6], adjacent_overlaps=[0, 0],
        observed_rows=6, observed_cycles=2, missing_cycles=1)
    for bad in (True, -1, 2.0, "3"):
        try:
            bounds([bad])
        except ValueError:
            continue
        raise AssertionError("Invalid count accepted")
    example = bounds([3] * 12)
    assert example["distinct"] == [3, 36] and example["adjacent_overlaps"] == [0, 33]
    # Illustration with equal one-cycle marginals and radically different dependence.
    p = Fraction(1, 2)
    assert p ** 12 == Fraction(1, 4096) and p / (p ** 12) == 2048
    # A uniformly shifted single block has identical marginal probabilities but
    # gives a different probability to a permutation with the same total.
    block = "0" * 6 + "1" * 6
    shifts = [block[i:] + block[:i] for i in range(12)]
    assert all(sum(int(state[i]) for state in shifts) == 6 for i in range(12))
    assert shifts.count(block) == 1 and shifts.count("01" * 6) == 0
    return dict(exhaustive_patterns=tested, hypothetical_twelve=example,
                hypothetical_all_pass=dict(shared=str(p), independent=str(p ** 12)),
                hypothetical_six_pass=dict(block="1/12", alternating="0"))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
