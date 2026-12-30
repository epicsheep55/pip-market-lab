"""Sharp overlap bounds for one projected cycle. No observations or eligibility claims."""
from itertools import product


def bounds(matched, complete, preliminary, pair_50, fresh_rows):
    """Return inclusive possible counts for preliminary AND 50-cent AND fresh."""
    counts = matched, complete, preliminary, pair_50, fresh_rows
    if any(type(v) is not int or not 0 <= v <= 3 for v in counts):
        raise ValueError("expected integer counts for one cycle of at most three candidates")
    room = min(matched, complete)
    if preliminary > matched or max(pair_50, fresh_rows) > room:
        raise ValueError("impossible matched population or completed subsets")
    # Complete includes unmatched candidates. The largest possible matched
    # complete set has 'room' places. Spread pair_50 and fresh over that set,
    # then put as many overlaps as possible outside the preliminary subset.
    forced_pair_overlap = max(0, pair_50 + fresh_rows - room)
    low = max(0, preliminary + forced_pair_overlap - matched)
    # Nest the pair subsets and cover their intersection with preliminary rows.
    return [low, min(preliminary, pair_50, fresh_rows)]


def _attainable():
    """Enumerate actual sets on a common universe, independent of the formula."""
    cases = {}
    for n in range(4):
        universe = range(1 << n)
        subsets = {s: tuple(t for t in universe if t & s == t) for s in universe}
        for matched, complete in product(universe, repeat=2):
            joint = subsets[matched & complete]
            for p, half, fresh in product(subsets[matched], joint, joint):
                key = tuple(x.bit_count() for x in (matched, complete, p, half, fresh))
                cases.setdefault(key, set()).add((p & half & fresh).bit_count())
    return cases


def proof():
    cases = _attainable()
    checks = 0

    def rejected(values):
        try:
            bounds(*values)
        except ValueError:
            return True
        return False

    for key in product(range(4), repeat=5):
        if key in cases:
            low, high = bounds(*key)
            if set(range(low, high + 1)) != cases[key]:
                raise ValueError("attainable counts differ from interval")
        elif not rejected(key):
            raise ValueError("infeasible counts accepted")
        checks += 1
    for position, invalid in product(range(5), (False, True, 1.0, -1, 4, None, "1")):
        trial = [1] * 5
        trial[position] = invalid
        if not rejected(trial):
            raise ValueError("invalid count type or range")
        checks += 1
    return {
        "checks": checks,
        "feasible_tuples": len(cases),
        "ambiguous_tuples": sum(len(options) > 1 for options in cases.values()),
        "disproof": "A completed pair can belong to an unmatched candidate. Even matched preliminary and fresh 50-cent evidence can refer to different rows.",
        "scope": "One cycle with at most three candidates. Even forced overlap cannot confirm both 74 bps legs, a fresh uncapped target, original order or independent review. No probability or credit follows.",
    }
