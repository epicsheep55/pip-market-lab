"""Count common support and compare schedules. No prices, outcomes, or trade code."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
    raise SystemExit("Use Python 3.12 -B with assertions enabled")
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
WEEK = "robustness/omit_jump"
DISPUTED = "robustness/peer_drop"
NAMES = tuple("BNB BTC ETH SOL TAO XRP ZEC".split())
PINS = {
    "support/Plan.md": "cc452a1fffa7270308b562a9b336d85dea473c16c88f7ce6c246833beeff7059",
    "Nominations.csv": "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
    "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2",
    "Nominated.json": "76892f4d642fb866817a256cc2cdbb4511dd393448bf107dd4ba3d2a7616e0fe",
}


def sha(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def slots(start, count):
    d = datetime.fromisoformat(start)
    return [(d + timedelta(hours=6 * i)).strftime("%Y-%m-%dT%H:%MZ") for i in range(count)]


def read_lists(path, names, clock):
    data = {n: [] for n in names}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        assert next(reader) == ["rule", "decision_utc", "symbol"]
        for name, dt, symbol in reader:
            assert name in data and (not symbol or symbol in NAMES)
            i = len(data[name])
            assert i < len(clock) and clock[i] == dt
            data[name].append(symbol)
    assert all(len(seq) == len(clock) for seq in data.values())
    for name in data:
        if name.startswith(("costs/", "robustness/")):
            assert all(not s or s == ref for s, ref in zip(data[name], data["original"], strict=True))
    return data


def later():
    for name, expected in PINS.items():
        assert sha(BASE / name) == expected, name
    archive = json.loads((BASE / "Freeze.json").read_bytes())
    counts = json.loads((BASE / "Nominated.json").read_bytes())
    assert counts["source"] == PINS["Nominations.csv"] and counts["seal"] == PINS["Freeze.json"]
    assert set(counts["nonempty"]) == {"original", *archive["rules"]}
    for name, pin in archive["rules"].items():
        assert sha(BASE / name / "rule.py") == pin
    clock = slots("2025-08-01", 2056)
    data = read_lists(BASE / "Nominations.csv", counts["nonempty"], clock)
    assert {n: sum(map(bool, seq)) for n, seq in data.items()} == counts["nonempty"]
    return clock, data


def model_names(data):
    return sorted(n for n in data if n.startswith("ideas/"))


def counts_for(data, filters):
    alternatives = model_names(data)
    assert len(alternatives) == 8
    qualified = []
    for i, pick in enumerate(data["original"]):
        if not pick:
            continue
        if sum(data[name][i] == pick for name in filters) >= 10:
            qualified.append((i, sum(data[name][i] == pick for name in alternatives)))
    # Repeat with nonempty time/ticker sets. Never count shared abstentions.
    def pairs(n):
        return {(i, s) for i, s in enumerate(data[n]) if s}
    tallies = Counter(pair for n in filters for pair in pairs(n))
    ten = {p for p, total in tallies.items() if total >= 10}
    idea_pairs = set.union(*(pairs(n) for n in alternatives))
    assert {i for i, _ in qualified} == {i for i, _ in ten}
    assert {i for i, k in qualified if not k} == {i for i, _ in ten - idea_pairs}
    return dict(filters=len(filters), times=len(data["original"]), at_least_ten=len(ten),
                zero_alternative_matches=len(ten - idea_pairs),
                with_alternative_match=len(ten & idea_pairs))


def support(data):
    # Equivalent to the frozen definitions, using per-ticker scores and no tie break.
    ideas = model_names(data)
    assert len(ideas) == 8
    out = {"confirmed": [], "plurality": []}
    for idx, w in enumerate(data[WEEK]):
        picks = [data[n][idx] for n in ideas]
        out["confirmed"].append(w if w and w in picks else "")
        scores = [(picks.count(s) + (s == w), s) for s in NAMES]
        second, first = sorted(scores)[-2:]
        out["plurality"].append(first[1] if first[0] >= 2 and first[0] > second[0] else "")
    return out


def preflight(raw):
    proposed = support(raw)
    indexed = {n: {(i, s) for i, s in enumerate(seq) if s} for n, seq in raw.items()}
    additions = {n: {(i, s) for i, s in enumerate(seq) if s} for n, seq in proposed.items()}
    assert len(indexed) == 25 and all(additions.values())
    pairs = []
    known = indexed.copy()
    for name, entries in additions.items():
        for prev, other in known.items():
            # Direct per-slot count agrees with the union defined by the common check.
            alt = raw[prev] if prev in raw else proposed[prev]
            joint = sum(bool(a) and a == b for a,b in zip(proposed[name], alt, strict=True))
            union = len(entries | other)
            assert joint == len(entries & other) <= union
            pairs.append((name, prev, joint, union))
        known[name] = entries
    assert len(pairs) == 51
    sys.path.insert(0, str(BASE / "preflight"))
    import review
    common = review.pairs(additions, indexed)
    flags = [(a,b,c,d) for a,b,c,d in pairs if 20*c >= 19*d]
    assert set(flags) == {(n,row["other"],row["shared"],row["union"]) for n,v in common.items()
                          for row in v["related"]}
    return dict(pair_count=len(pairs), at_least_95=flags, closest=[
        max((r for r in pairs if r[0] == n), key=lambda r: r[2]/r[3]) for n in proposed],
        nonempty={n:len(s) for n,s in additions.items()},
        sha256={n:hashlib.sha256(",".join(seq).encode("ascii")).hexdigest() for n,seq in proposed.items()})


def main():
    clock, data = later()
    filters = {n for n in data if n.startswith(("costs/", "robustness/"))}
    assert len(filters) == 16 and DISPUTED in filters
    results = dict(plan=PINS["support/Plan.md"], input=PINS["Nominations.csv"], code=sha(Path(__file__)),
                   counts=[counts_for(data, filters), counts_for(data, filters - {DISPUTED})],
                   preflight=preflight(data))
    saved = json.dumps(results, indent=2) + "\n"
    dest = HERE / "Overlap.json"
    if sys.argv[1:] == ["--save"]:
        with dest.open("x", encoding="utf-8", newline="") as f:
            f.write(saved)
    assert dest.read_text(encoding="utf-8") == saved
    print(saved)


if __name__ == "__main__":
    main()
