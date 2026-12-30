"""Recount votes without access to prices, outcomes or selector implementations."""
import csv
import hashlib
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREV = HERE.parents[1] / "round7" / "calculator"
BASE = HERE.parents[2]
sys.path.insert(0, str(PREV))
from freeze import WEEK, TICKERS, clock, digest, read_rows, require, save_csv

OMISSIONS = ("full", *sorted(TICKERS), "TAO+ZEC")
INPUTS = {
    BASE / "support/Availability.md": "83565f86c0fa0d924e69f8b717293fefbfef502ac07f7dffea4db6ec58d4b210",
    BASE / "Nominations.csv": "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
    BASE / "support/Earlier.csv": "1d497cfd201e83c4acdea9233f106a984717a86ff7e6e65e4026689610f33cae",
    BASE / "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2",
    PREV / "freeze.py": "4dd3da3a8d4deebafc10134ab9ac33ca624e73148d0bba78f05330fe3e5113fb",
    PREV / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
}


def load_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def choice(votes, excluded):
    require(len(votes) == 9, "wrong panel")
    totals = {ticker: votes.count(ticker) for ticker in TICKERS - excluded}
    high = max(totals.values(), default=0)
    winners = [s for s, count in totals.items() if count == high and high >= 2]
    return winners[0] if len(winners) == 1 else ""


def fingerprint(series):
    return hashlib.sha256(",".join(series).encode("ascii")).hexdigest()


def summarize(period, omitted, base, picks, reuse):
    pairs = list(zip(base, picks, strict=True))
    new = sum(not old and bool(now) for old, now in pairs)
    lost = sum(bool(old) and old != now for old, now in pairs)
    alternate = sum(bool(old) and bool(now) and old != now for old, now in pairs)
    blanked = sum(bool(old) and not now for old, now in pairs)
    changed = sum(old != now for old, now in pairs)
    nominations = sum(map(bool, picks))
    require(changed == new + lost and lost == alternate + blanked, "change categories")
    require(nominations == sum(map(bool, base)) + new - blanked, "name count")
    return dict(period=period, omitted=omitted, reviews=len(base), nominations=nominations,
                changed=changed, new_from_tie=new, lost=lost, alternate=alternate,
                abstained=blanked, sha256=fingerprint(picks), reused=reuse)


def overlaps(period, all_picks):
    distinct = {k: {(i, s) for i, s in enumerate(series) if s} for k, series in all_picks.items()}
    for a, b in itertools.combinations(OMISSIONS, 2):
        matched = len(distinct[a] & distinct[b])
        union = len(distinct[a] | distinct[b])
        require(union > 0, "empty schedules")
        yield dict(period=period, first=a, second=b, intersection=matched, union=union,
                   at_least_95=int(20 * matched >= 19 * union), identical=int(matched == union))


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    for path, pin in INPUTS.items():
        require(digest(path) == pin, "archive changed " + path.name)
    names = {"original", *json.loads((BASE / "Freeze.json").read_bytes())["rules"]}
    ideas = tuple(sorted(n for n in names if n.startswith("ideas/")))
    require(len(ideas) == 8 and len(names) == 25, "unexpected selector panel")
    previous = {r["decision_utc"]: r for r in load_csv(PREV / "Choices.csv")}
    require(len(previous) == 3584, "incomplete earlier control")
    choices, schedules, pairs = [], [], []
    verified = 0
    for period, filename in (("early", "support/Earlier.csv"), ("later", "Nominations.csv")):
        slots = clock(period)
        expected = names if period == "later" else {*ideas, WEEK, "original"}
        raw = read_rows((BASE / filename).read_text(encoding="utf-8-sig"), expected, slots)
        votes = [tuple(raw[n][i] for n in (WEEK, *ideas)) for i in range(len(slots))]
        variants = {}
        for omitted in OMISSIONS:
            excluded = set(omitted.split("+")) if omitted != "full" else set()
            sequence = [choice(row, excluded) for row in votes]
            require(any(sequence) and not excluded.intersection(sequence), "empty list or blocked nomination")
            if not excluded:
                for t, pick in zip(slots, sequence, strict=True):
                    require(previous[t]["period"] == period and previous[t]["plurality"] == pick, "original mismatch")
                    verified += 1
            duplicate = next((k for k, old in variants.items() if old == sequence), "")
            variants[omitted] = sequence
            for before, after, panel in zip(variants["full"], sequence, votes, strict=True):
                if before and before != after:
                    require(before in excluded, "an available leader changed")
                if not before and after:
                    top = max(panel.count(s) for s in TICKERS)
                    require(top >= 2 and sum(panel.count(s) == top for s in TICKERS) >= 2, "not an old tie")
            schedules.append(summarize(period, omitted, variants["full"], sequence, duplicate))
            choices.extend(dict(period=period, omitted=omitted, decision_utc=t, symbol=pick)
                           for t, pick in zip(slots, sequence, strict=True))
        pairs.extend(overlaps(period, variants))
    require(verified == 3584 and len(schedules) == 18 and len(pairs) == 72, "missing comparisons")
    require(all(digest(p) == pin for p, pin in INPUTS.items()), "changed input")
    outputs = {"Choices.csv": choices, "Schedules.csv": schedules, "Overlap.csv": pairs}
    for name, rows in outputs.items():
        save_csv(HERE / name, rows)
    receipt = dict(full_decisions_matched=verified, rows=len(choices), schedules=len(schedules),
                   alternatives=len(schedules) - 2, duplicates=sum(bool(r["reused"]) for r in schedules),
                   high_overlap=[r for r in pairs if r["at_least_95"]],
                   inputs={p.relative_to(BASE).as_posix(): sha for p, sha in INPUTS.items()},
                   derive_sha256=digest(Path(__file__)),
                   outputs={name: digest(HERE / name) for name in outputs})
    (HERE / "Frozen.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
