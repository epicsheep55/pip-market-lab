"""Bound matched fresh-size counts using integer milliseconds and synthetic rows."""
from itertools import combinations, product
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
NOW, PUBLICATION, REVIEW = 1_000_000, 999_000, 998_000
SIZES = (500_000, 820_000)


def example(amounts):
    rows = []
    for amount, entry in zip(amounts, (939_875, 950_000), strict=True):
        sale = entry + 2_000
        deadline = entry + 60_000
        if not entry <= sale <= REVIEW <= PUBLICATION <= deadline:
            raise ValueError("not a previously valid pair")
        rows.append(dict(size=amount, entry=entry, exit=sale, deadline=deadline, fresh=NOW <= deadline))
    visible = dict(candidates=len(rows), matched=len(rows), requested=len(rows), complete=len(rows),
                   pair_50=amounts.count(SIZES[0]), pair_82=amounts.count(SIZES[1]),
                   fresh_rows=sum(r["fresh"] for r in rows), now_ms=NOW,
                   fresh_until_ms=max(r["deadline"] for r in rows))
    return dict(rows=rows, visible=visible, fresh_size=next(r["size"] for r in rows if r["fresh"]))


def bounds(total, amount_count, fresh):
    if not all(type(n) is int and 0 <= n <= total for n in (total, amount_count, fresh)):
        raise ValueError("invalid matched counts")
    return max(0, fresh - (total - amount_count)), min(fresh, amount_count)


def compute():
    left, right = example(SIZES), example(SIZES[::-1])
    if left["visible"] != right["visible"] or {left["fresh_size"],right["fresh_size"]} != set(SIZES):
        raise ValueError("counterexample failed")
    comparisons = 0
    for total in range(4):
        for sizes in product((*SIZES, None), repeat=total):
            for fresh in range(total + 1):
                for amount in SIZES:
                    observed = {sum(sizes[i] == amount for i in subset)
                                for subset in combinations(range(total), fresh)}
                    lo, hi = bounds(total, sizes.count(amount), fresh)
                    if observed != set(range(lo, hi+1)):
                        raise ValueError("bounds did not match all placements")
                    comparisons += 1
    return dict(synthetic=True, comparisons=comparisons, inputs=[left,right])


def verify():
    result = compute()
    if result != json.loads((HERE / "Sizes.json").read_bytes()):
        raise ValueError("size evidence mismatch")
    return result["comparisons"]


if __name__ == "__main__":
    print(verify())
