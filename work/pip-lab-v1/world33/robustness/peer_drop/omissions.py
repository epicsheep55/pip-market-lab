"""Exact leave-one-out check of the frozen PIP-529 comparison."""
import csv
import hashlib
import io
import json
from collections import defaultdict
from fractions import Fraction
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTCOMES = HERE.parents[2] / "teams/company_only/cross/Outcomes.csv"
SHA = "bba19c4ad36d6d64131e5cd08ef45510373214ddcbe77fc8eaf673388fa3acc2"


def _edges(ranked, roster):
    """Move the hole one position at a time. Only one remaining rank changes."""
    n = len(ranked)
    if [rank for rank, _, _ in ranked] != list(range(1, n+1)):
        raise ValueError("bad prior ranks")
    names = {s for _, s, _ in ranked}
    if len(names) != n or n <= 8:
        raise ValueError("bad cohort")
    cash = [c for _, _, c in ranked]
    # Across all original 8-subsets, rank i (zero based) wins when all seven
    # other names come from the n-i-1 later ranks.
    total = sum(c*comb(n-i-1, 7) for i, c in enumerate(cash))
    for absent in roster - names:
        yield absent, cash[0] - total/comb(n, 8)
    # First omit the leading name. Exactly its winning subsets disappear.
    reduced = total - cash[0]*comb(n-1, 7)
    denominator = comb(n-1, 8)
    for i, (_, omitted, _) in enumerate(ranked):
        leader = cash[1] if i == 0 else cash[0]
        yield omitted, leader - reduced/denominator
        if i+1 < n:
            reduced += (cash[i] - cash[i+1])*comb(n-2-i, 7)


def run():
    """Return the number of per-name means reconciled within one microdollar."""
    raw = OUTCOMES.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("changed cohort")
    data = defaultdict(lambda: defaultdict(list))
    names = set()
    for row in csv.DictReader(io.StringIO(raw.decode("ascii"))):
        if row["months"] == "12":
            ticker = row["ticker"]
            data[row["cost"]][row["start"]].append(
                (int(row["rank"]), ticker, Fraction(row["cash"])))
            names.add(ticker)
    if len(names) != 128 or set(data) != {"standard", "stress"}:
        raise ValueError("unexpected roster or cost")
    report = json.loads((HERE.parent/"Result.json").read_text(encoding="utf-8-sig"))
    checked = 0
    for cost, dates in data.items():
        january = [d for d in dates if d.endswith("-01")]
        if len(dates) != 115 or len(january) != 10:
            raise ValueError("unexpected start counts")
        edges = {d: dict(_edges(sorted(group), names)) for d, group in dates.items()}
        for window, starts in (("january", january), ("rolling", dates)):
            reference = report[cost][window]["omit"]["all_edges"]
            if reference.keys() != names:
                raise ValueError("omission set mismatch")
            for symbol in names:
                calculated = sum(edges[d][symbol] for d in starts)/len(starts)
                if abs(calculated-Fraction(str(reference[symbol]))) > Fraction(1, 10**6):
                    raise ValueError((cost, window, symbol))
                checked += 1
    return checked


if __name__ == "__main__":
    print(json.dumps(run()))
