"""Single native tier. An admission remains an admission if the exit is pending."""
from collections import Counter
from itertools import product


def cases():
    grid = []
    for length in range(4):
        for seq in product(("refused", "unverified", "admitted"), repeat=length):
            if "admitted" in seq:
                verdict = "demonstrated"
            elif "unverified" in seq:
                verdict = "unresolved"
            elif length < 3:
                verdict = "insufficient"
            else:
                verdict = "unsupported"
            grid.append((seq, verdict))
    return grid


def proof():
    grid = cases()
    totals = Counter(verdict for _, verdict in grid)
    # For a length n there are 3**n words, 2**n without an admission,
    # and exactly one containing neither admission nor an evidence gap.
    if len(dict(grid)) != 40 or totals != dict(demonstrated=25, unresolved=11,
                                             unsupported=1, insufficient=3):
        raise AssertionError(totals)
    for n in range(4):
        counts = Counter(v for seq, v in grid if len(seq) == n)
        if (sum(counts.values()), counts["demonstrated"], counts["unresolved"]) != (
                3**n, 3**n-2**n, 2**n-1):
            raise AssertionError(n)
    return dict(checks=len(grid), synthetic=True, counts=dict(totals),
                decision="A documented admission demonstrates tier coverage even if its exit remains unresolved. Only three documented refusals disprove coverage.",
                disproof="A refusal followed by an admission defeats the stronger universal claim but demonstrates the narrower admission claim.",
                next_test="Require complete settlement and cost records separately before any after-cost comparison.",
                profit_established=False, credit_added=0, verified_trades=0, live_authority=False)
