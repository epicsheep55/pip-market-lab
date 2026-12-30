"""PIP-243. Offline independent recomputation, CPython 3.12."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
import json
import sys
import unicodedata

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "solana_catalog" / "Snapshot.json"
DIGEST = "53146f1618c2177ef6ce4d72057c9f3a5d7c9f3b9991dc6aa6bf6c8962c2bc49"
TOLERANCE = ("0", "0.01", "0.1", "1", "5", "10")
FIELDS = ("tvl", "volume_24h")


def norm(label):
    return unicodedata.normalize("NFKC", label).strip().casefold()


def maxima(data, tolerance, fields):
    # Every pair must fit every requested dimension, including both endpoints.
    # This makes a qualifying subset exactly a clique. No chained near-neighbours.
    bounds = 1 + Fraction(tolerance) / 10_000
    values = {i: [Fraction(row[f]) for f in fields] for i, row in data.items()}
    if any(v <= 0 for row in values.values() for v in row):
        raise ValueError("ratio fields must be positive")
    edges = {i: set() for i in data}
    for a, b in combinations(sorted(data), 2):
        if all(max(x, y) <= bounds * min(x, y)
               for x, y in zip(values[a], values[b], strict=True)):
            edges[a].add(b)
    winners = []
    best = 0

    def extend(prefix, rest):
        nonlocal best, winners
        if len(prefix) + len(rest) < best:
            return
        if not rest:
            if len(prefix) > best:
                winners = []
                best = len(prefix)
            winners.append(prefix)
            return
        for i in sorted(rest):
            extend(prefix + [i], rest & edges[i])

    extend([], set(data))
    return {"size": best, "ties": len(winners), "rows": winners}


def windows(rows, bps):
    return {f: maxima(rows, bps, FIELDS if f == "joint" else [f])
            for f in (*FIELDS, "joint")}


def summarize_symbols(rows, transform):
    labels = Counter(transform(row["symbol"]) for row in rows.values())
    repeats = {k: n for k, n in labels.items() if n > 1}
    return {"distinct": len(labels), "repeated": repeats,
            "members": sum(repeats.values()), "excess": len(rows) - len(labels),
            "pairs": sum(n * (n - 1) // 2 for n in repeats.values())}


def mass(rows):
    return {"count": len(rows),
            **{f: str(sum(Decimal(row[f]) for row in rows.values())) for f in FIELDS}}


def size_counts(draws):
    return {f: Counter(d[f]["size"] for d in draws) for f in (*FIELDS, "joint")}


def overlap_test(rows):
    # Fix TVL values in place. Shuffle USDC volume assignments only. A unique
    # largest volume group occupies each same-size subset equally often.
    scoped = {i: r for i, r in rows.items() if r["quote"] == "USDC"}
    groups = windows(scoped, "1")
    [a], [b] = (groups[f]["rows"] for f in FIELDS)
    observed = len(set(a).intersection(b))
    counts = Counter(len(set(a).intersection(assigned))
                     for assigned in combinations(sorted(scoped), len(b)))
    denom = sum(counts.values())
    tails = {
        "at_least_observed": sum(n for k, n in counts.items() if k >= observed),
        "at_most_observed": sum(n for k, n in counts.items() if k <= observed),
        "no_more_probable": sum(n for n in counts.values() if n <= counts[observed]),
    }
    return {"n": len(scoped), "tvl_rows": a, "volume_rows": b, "observed_overlap": observed,
            "counts": counts, "assignments": denom, "tail_counts": tails,
            "probabilities": {k: str(Fraction(n, denom)) for k, n in tails.items()}}


def calculate():
    blob = SOURCE.read_bytes()
    if sha256(blob).hexdigest() != DIGEST:
        raise ValueError("snapshot digest mismatch")
    src = json.loads(blob)
    rows = dict(enumerate(src["shortlist"], start=1))
    labels = {}
    for i, row in rows.items():
        labels.setdefault(norm(row["symbol"]), i)
    kept = {i: rows[i] for i in labels.values()}
    quotes = Counter(row["quote"] for row in rows.values())
    removed = {i: windows({j: r for j, r in rows.items() if j != i}, "1") for i in rows}
    all_groups = {tol: windows(rows, tol) for tol in TOLERANCE}
    choices = [[i for i, row in rows.items() if norm(row["symbol"]) == label]
               for label in labels]
    permutations = [windows({i: rows[i] for i in chosen}, "1")
                    for chosen in product(*choices)]
    subsets = {
        "remove_every_repeated_label": {a[0]: rows[a[0]] for a in choices if len(a) == 1},
        "remove_every_ambiguous_flag": {i: r for i, r in rows.items() if not r["ambiguous_symbol"]},
        "without_usdc": {i: r for i, r in rows.items() if r["quote"] != "USDC"},
    }
    return {
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": DIGEST, "assessed_ms": src["assessed_ms"],
        "distinct_base_mints": len({r["mint"] for r in rows.values()}),
        "distinct_pools": len({r["pool"] for r in rows.values()}),
        "missing_observation_time": sum(r["observation_ms"] is None for r in rows.values()),
        "reported_ambiguity_count_in_429": src["mints_with_shared_symbol"],
        "ambiguous_shortlist_rows": [i for i, r in rows.items() if r["ambiguous_symbol"]],
        "exact": summarize_symbols(rows, str), "normalized": summarize_symbols(rows, norm),
        "quotes": {q: mass({i: r for i, r in rows.items() if r["quote"] == q}) for q in quotes},
        "quote_hhi": str(sum(Decimal(n) ** 2 for n in quotes.values()) / len(rows) ** 2),
        "all": mass(rows), "windows_bps": all_groups,
        "cohort_mass_1bp": {field: [mass({i: rows[i] for i in group})
                                    for group in result["rows"]]
                            for field, result in all_groups["1"].items()},
        "leave_one_out_1bp_size_frequencies": size_counts(removed.values()),
        "retain_first_1bp": {"n": len(kept), "windows": windows(kept, "1")},
        "all_one_per_symbol_1bp": {"combinations": len(permutations),
                                   "size_frequencies": size_counts(permutations)},
        "subsets_1bp": {name: {"n": len(sub), "windows": windows(sub, "1")}
                         for name, sub in subsets.items()},
        "conditional_usdc_overlap_1bp": overlap_test(rows),
    }


def self_check():
    # Two edges cannot connect all three if extrema exceed tolerance.
    mock = {1: {"x": "10000", "y": "10000"}, 2: {"x": "10001", "y": "10002"},
            3: {"x": "10002", "y": "10000"}}
    assert maxima(mock, "1", ["x"])["rows"] == [[1, 2], [2, 3]]
    assert maxima(mock, "0", ["y"])["rows"] == [[1, 3]]
    assert maxima(mock, "1", ["x", "y"])["size"] == 1
    assert maxima(mock, "2", ["x", "y"])["size"] == 3
    assert norm(" AＢC ") == norm("abc")
    assert norm("a-b") != norm("ab")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Run with Python 3.12 and assertions enabled")
    self_check()
    result = calculate()
    encoded = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    out = HERE / "Review.json"
    if "--check" in sys.argv:
        if encoded != out.read_bytes():
            raise RuntimeError("review changed")
        print("Review matches")
    else:
        out.write_bytes(encoded)
        print(json.dumps({k: v for k, v in result.items() if k != "windows_bps"}))
        for t, group in result["windows_bps"].items():
            print(t, {k: [v["size"], v["ties"], v["rows"][0]] for k, v in group.items()})
