"""Form the full-cap list from dated ballots and prior closes only, before settlement."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[1]
BASE = HERE.parents[2]
R7 = EVIDENCE / "round7/calculator"
R5 = EVIDENCE / "round5/calculator"
sys.path[:0] = [str(R7), str(R5)]
from freeze import WEEK, read_rows, clock, save_csv
import replay as r
from calculate import digest, require, size

PERIODS = ("early", "later")
FEES = (0, 200)
MODES = ("daily", "continuation")
PINS = {
    BASE / "feasible/Plan.md": "912ed765e2b4a07c15f7e25af526bbe956c7cd52c13f269781ba3200beee181d",
    BASE / "lookup/Plan.md": "27201548af8a7138e044939d945b8b9fe20ab4d4dd2ca062323a3cc9ea0e2333",
    BASE / "lookup/index.py": "f365ce90ec413adaa3a06c868d1b47384bb7cd97607aaa44b133950ebac09bcf",
    BASE / "lookup/Catalog.json": "f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044",
    BASE / "Nominations.csv": "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
    BASE / "support/Earlier.csv": "1d497cfd201e83c4acdea9233f106a984717a86ff7e6e65e4026689610f33cae",
    BASE / "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2",
    R7 / "freeze.py": "4dd3da3a8d4deebafc10134ab9ac33ca624e73148d0bba78f05330fe3e5113fb",
    R7 / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    R5 / "replay.py": "0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063",
}


def plurality(votes):
    counts = Counter(s for s in votes if s)
    top = max(counts.values(), default=0)
    winners = [s for s, n in counts.items() if n == top and n >= 2]
    return winners[0] if len(winners) == 1 else ""


def choose(votes, closes, rules, balance, fixed):
    """Neither the next opening nor a sale result is available to this function."""
    require(len(votes) == 9, "expected nine choices")
    nominated = {s for s in votes if s}
    require(all(s in rules and s in closes for s in nominated), "unknown vote")
    require(all(closes[s].is_finite() and closes[s] > 0 for s in nominated), "missing prior close")
    removed = tuple(s for s in sorted(nominated) if size(rules[s], closes[s], balance, fixed) is None)
    kept = [s for s in votes if s and s not in removed]
    winner = plurality(kept)
    return dict(symbol=winner, removed=removed, remaining_votes=len(kept),
                winner_votes=kept.count(winner) if winner else 0)


def ballots():
    for file, pin in PINS.items():
        require(digest(file) == pin, "changed archive " + file.name)
    names = {"original", *json.loads((BASE / "Freeze.json").read_bytes())["rules"]}
    ideas = sorted(n for n in names if n.startswith("ideas/"))
    require(len(ideas) == 8 and len(names) == 25, "selector count")
    with (R7 / "Choices.csv").open(encoding="utf-8", newline="") as f:
        old = {x["decision_utc"]: x for x in csv.DictReader(f)}
    result = {}
    for p, source in (("early", "support/Earlier.csv"), ("later", "Nominations.csv")):
        dates = clock(p)
        expected = names if p == "later" else {*ideas, WEEK, "original"}
        inputs = read_rows((BASE / source).read_text(encoding="utf-8-sig"), expected, dates)
        for i, t in enumerate(dates):
            votes = tuple(inputs[n][i] for n in (WEEK, *ideas))
            require(old[t]["period"] == p and old[t]["weekly"] == votes[0] and
                    old[t]["plurality"] == plurality(votes), "old vote mismatch")
            result[t] = votes
    require(len(result) == len(old) == 3584, "decision coverage")
    return result


def previous(prices, hour):
    return {s: prices[s][hour-1].close for s in r.c.TICKERS}


def create(period, micro, votes, prices, rules):
    rows = []
    for h in range(*r.PERIODS[period], 6):
        t = r.stamp(period, h)
        raw = votes[t]
        result = choose(raw, previous(prices, h), rules, D(8), D(micro) / 1000000)
        original = plurality(raw)
        require(not result["symbol"] or raw.count(result["symbol"]) >= 2, "unlisted winner")
        require(not original or original in result["removed"] or original == result["symbol"],
                "eligible prior winner changed")
        result["removed"] = "|".join(result["removed"])
        rows.append(dict(period=period, micro=micro, decision_utc=t, original=original, **result))
    before = [x["original"] for x in rows]
    after = [x["symbol"] for x in rows]
    changed = sum(a != b for a, b in zip(before, after, strict=True))
    added = sum(not a and bool(b) for a, b in zip(before, after, strict=True))
    lost = sum(bool(a) and not b for a, b in zip(before, after, strict=True))
    swap = changed - added - lost
    require(any(after) and sum(map(bool, before)) + added-lost == sum(map(bool, after)), "nomination totals")
    return rows, dict(period=period, micro=micro, reviews=len(rows), original_nominations=sum(map(bool, before)),
                      nominations=sum(map(bool, after)), changed=changed, from_blank=added, to_blank=lost,
                      replaced=swap, sha256=hashlib.sha256(",".join(after).encode("ascii")).hexdigest())


def catalog_check(rows, stats):
    sys.path.insert(0, str(BASE / "lookup"))
    import index as lookup
    registry = json.loads((BASE / "lookup/Catalog.json").read_bytes())
    require(len(registry["registry"]) == 98, "prior registry")
    prior, cross = [], []
    for p in PERIODS:
        by_fee = {}
        for f in FEES:
            local = [x for x in rows if x["period"] == p and x["micro"] == f]
            name = "feasible_" + str(f)
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(["rule", "decision_utc", "symbol"])
            w.writerows((name, x["decision_utc"], x["symbol"]) for x in local)
            by_fee[f] = {(x["decision_utc"], x["symbol"]) for x in local if x["symbol"]}
            signature = next(row["sha256"] for row in stats if row["period"] == p and row["micro"] == f)
            for mode in MODES:
                result = lookup.check(p, "all", f, mode, [buf.getvalue().encode("ascii")])[name]
                require(signature == result["fingerprint"] and not result["keeper"], "catalog identity")
                require(not result["recorded"] and not result["exact"], "existing list requires result reuse")
                prior.append(result)
        left, right = by_fee[0], by_fee[200]
        inter, union = len(left & right), len(left | right)
        cross.append(dict(period=p, common=inter, union=union, at_least_95=20 * inter >= 19 * union,
                          identical=left == right))
    return dict(records=prior, cross_charge=cross)


def main():
    require(sys.version_info[:2] == (3, 12), "Python 3.12 -B -I -S required")
    votes = ballots()
    rules, prices = r.get_inputs()
    rows, stats = [], []
    for p in PERIODS:
        for f in FEES:
            selections, counts = create(p, f, votes, prices[p], rules)
            rows.extend(selections)
            stats.append(counts)
    save_csv(HERE / "Choices.csv", rows)
    save_csv(HERE / "Schedules.csv", stats)
    registry = catalog_check(rows, stats)
    (HERE / "Lookup.json").write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    lock = dict(old_choices_matched=len(votes), choices=len(rows), schedules=stats,
                exact_catalog_matches=sum(bool(x["exact"]) for x in registry["records"]),
                neighboring_catalog_checks=sum(bool(x["related"]) for x in registry["records"]),
                cross_charge=registry["cross_charge"],
                inputs={p.relative_to(BASE).as_posix(): h for p, h in PINS.items()},
                source_sha256=digest(HERE / "choose.py"),
                outputs={k: digest(HERE / k) for k in ("Choices.csv", "Schedules.csv", "Lookup.json")})
    (HERE / "Frozen.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(lock, indent=2))


if __name__ == "__main__":
    main()
