"""PIP-419. Count prior guard decisions, without pricing or account inputs."""
import argparse
import csv
import hashlib
import runpy
from collections import Counter
from datetime import timedelta
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PRIOR = OUT.parents[1] / "round49/expansion/logic.py"
PLAN = "f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139"
if hashlib.sha256(PRIOR.read_bytes()).hexdigest() != "f581106ed35205dbc6b384d1ad510f1f27bdfbfa6c661083284dd7de0804f3b2":
    raise ValueError("prior schedule helper changed")
lib = runpy.run_path(str(PRIOR))
read, require = lib["read"], lib["require"]
STATES = ("buy", "sell", "nonpositive", "pass")


def compare(row, raw, new):
    require(raw == row["candidate"] and new == row["winner"], "choice mismatch")
    a, b = row["base"], row["extra"]
    if raw:
        require(raw in lib["COINS"] and a in STATES and b in STATES, "candidate or guard status")
        allowed = a == b == "pass"
        require(new == (raw if allowed else ""), "guarded symbol")
        change = "retained" if allowed else "dropped"
    else:
        require(a == b == "blank" and not new, "blank propagated incorrectly")
        change = "both_blank"
    return dict(raw=raw, new=new, base=a, extra=b, transition=change)


def summarize(tag, rows):
    counts = Counter((r["base"], r["extra"]) for r in rows)
    prior = sum(bool(r["raw"]) for r in rows)
    after = sum(bool(r["new"]) for r in rows)
    both_failed = sum(counts[a, b] for a, b in product(STATES[:-1], repeat=2))
    record = dict(tag, reviews=len(rows), both_blank=counts["blank", "blank"],
                  raw_picks=prior, new_picks=after, dropped=prior-after,
                  both_failed=both_failed)
    for i, name in enumerate(("base", "extra")):
        for status in STATES:
            record[f"{name}_{status}"] = sum(n for key, n in counts.items() if key[i] == status)
        require(sum(record[f"{name}_{s}"] for s in STATES) == prior, "single charge totals")
        record[f"removed_vs_{name}_pass"] = record[f"{name}_pass"] - after
    for a, b in product(STATES, repeat=2):
        record[f"base_{a}_extra_{b}"] = counts[a, b]
    require(counts["pass", "pass"] == after, "both required")
    require(record["both_blank"] + prior == len(rows), "original count")
    require(both_failed + record["removed_vs_base_pass"] + record["removed_vs_extra_pass"] ==
            record["dropped"], "veto attribution")
    return record


def run(choices, ranks):
    require(hashlib.sha256((ROOT/"Plan.md").read_bytes()).hexdigest() == PLAN, "plan")
    raw = read(lib["RAW"]/"breadth/Choices.csv", lib["PRIOR_CHOICES"], ("decision",))
    new = read(ROOT/"breadth/Choices.csv", choices, ("decision",))
    guard = read(ROOT/"breadth/Ranks.csv", ranks, ("feed", "decision"))
    require(len(raw) == len(new) == 1948 and len(guard) == 3896, "clock counts")
    require(list(next(iter(guard.values()))) == "feed decision candidate base extra winner".split(), "ranks schema")
    records, results = [], []
    for feed in lib["FEEDS"]:
        rows = []
        for i in range(1948):
            d = (lib["START"] + timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:%MZ")
            row = compare(guard[feed, d], raw[d,][feed], new[d,][feed])
            rows.append(dict(feed=feed, decision=d, **row))
        records.extend(rows)
        for window, subset in (("full", rows), ("restart", rows[-488:])):
            results.append(summarize(dict(window=window, feed=feed), subset))
    outputs = (("Changes.csv", records), ("Logic.csv", results))
    require(all(not (OUT/name).exists() for name, _ in outputs), "retain earlier output")
    for name, table in outputs:
        with (OUT/name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(table[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
        print(name, len(table), hashlib.sha256((OUT/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--choices", required=True)
    cli.add_argument("--ranks", required=True)
    args = cli.parse_args()
    run(args.choices, args.ranks)
