"""PIP field cycles 17738–17749. Only the four released counters are used.

Both extrema have the same witness. In cycle order there are 3, 1, 2, 1
and then eight groups of 3 residual matched rows. Each carries zero marks.
Residual means neither reported pair size. It says nothing about the size
attempted, the existence of any other quote, or actual economics.

Pooling these cycles, combining the two measured sizes or allowing duplicate
ballots moves neither endpoint. The fraction unmarked among covered halves
is undefined because its denominator is zero.
"""

from itertools import product


_MATCHED = (3, 1, 2, 1, 3, 3, 3, 3, 3, 3, 3, 3)
_WITNESS = {17738 + i: (("residual", 0),) * m for i, m in enumerate(_MATCHED)}


def _assignments(m, half, other, marks):
    for kinds in product(("half", "other", "residual"), repeat=m):
        if kinds.count("half") != half or kinds.count("other") != other:
            continue
        for votes in product(range(marks + 1), repeat=m):
            if sum(votes) == marks:
                yield tuple(zip(kinds, votes, strict=True))


def tests(projected, summary) -> int:
    """Check 12 unique witnesses, the pooled totals and both reported bounds."""
    if type(projected) is not list or len(projected) != 12:
        raise AssertionError("incomplete cycle projection")
    counts = [0, 0, 0, 0]
    for i, row in enumerate(projected):
        if (type(row) is not tuple or len(row) != 5 or any(type(v) is not int for v in row)
                or row != (17738 + i, _MATCHED[i], 0, 0, 0)):
            raise AssertionError(("projection changed", 17738 + i))
        cycle, *terms = row
        # Exhaust every assignment, including repeated marks per row.
        # The sole survivor also satisfies the stricter single-vote rule.
        if list(_assignments(*terms)) != [_WITNESS[cycle]]:
            raise AssertionError(("unexpected alternative", cycle))
        counts = [a + b for a, b in zip(counts, terms, strict=True)]

    # Even by pooling and merging the sizes there is no eligible half.
    if (counts[0], counts[1] + counts[2], counts[3]) != (31, 0, 0):
        raise AssertionError("pooled totals changed")
    observed = [entry for cycle in _WITNESS.values() for entry in cycle]
    for name in ("raw", "unique"):
        if name == "unique" and any(marks > 1 for _, marks in observed):
            raise AssertionError("duplicate marks")
        n = observed.count(("half", 0))
        got = summary.get(name)
        if type(got) is not tuple or got != (n, n) or any(type(v) is not int for v in got):
            raise AssertionError(("incorrect extremal bounds", name))
    return len(projected) + 3
