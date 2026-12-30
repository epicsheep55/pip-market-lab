"""Phase one reads only raw nominations and plan metadata. Prices and account files are out of scope."""
import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
PERIODS = {"early": ("2024-07-08", 1528), "later": ("2025-08-01", 2056)}
TICKERS = frozenset("BNB BTC ETH SOL TAO XRP ZEC".split())
WEEK = "robustness/omit_jump"
STRATEGIES = ("weekly", "confirmed", "plurality")
RAW = {"early": BASE / "support/Earlier.csv", "later": BASE / "Nominations.csv"}
PINS = {"support/Plan.md": "cc452a1fffa7270308b562a9b336d85dea473c16c88f7ce6c246833beeff7059",
        "Nominations.csv": "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
        "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2"}


def digest(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def clock(period):
    first, slots = PERIODS[period]
    start = datetime.fromisoformat(first)
    return [(start + timedelta(hours=6 * i)).strftime("%Y-%m-%dT%H:%MZ") for i in range(slots)]


def read_rows(raw, names, times):
    reader = csv.reader(io.StringIO(raw, newline=""), strict=True)
    require(next(reader, []) == ["rule", "decision_utc", "symbol"], "unexpected header")
    schedules = {n: [] for n in names}
    for line in reader:
        require(len(line) == 3, "wrong number of fields")
        name, t, symbol = line
        require(name in schedules and (symbol == "" or symbol in TICKERS), "unknown selector or coin")
        n = len(schedules[name])
        require(n < len(times) and times[n] == t, "missing, duplicate, reordered or extra decision")
        schedules[name].append(symbol)
    for name, picks in schedules.items():
        require(len(picks) == len(times), "incomplete selector " + name)
        if name.startswith(("costs/", "robustness/")):
            require(all(not s or s == base for s, base in zip(picks, schedules["original"], strict=True)),
                    "filter nominated an alternative coin")
    return schedules


def support(weekly, alternatives):
    require(len(alternatives) == 8, "eight inputs required")
    votes = Counter(x for x in alternatives if x)
    confirmed = weekly if weekly and votes[weekly] > 0 else ""
    if weekly:
        votes[weekly] += 1
    leaders = votes.most_common(2)
    if not leaders or leaders[0][1] < 2 or (len(leaders) == 2 and leaders[0][1] == leaders[1][1]):
        return confirmed, ""
    return confirmed, leaders[0][0]


def derive(period, expected, ideas):
    times = clock(period)
    schedules = read_rows(RAW[period].read_text(encoding="utf-8-sig"), expected, times)
    results = []
    for i, t in enumerate(times):
        w = schedules[WEEK][i]
        confirmed, plurality = support(w, [schedules[n][i] for n in ideas])
        results.append(dict(period=period, decision_utc=t, weekly=w, confirmed=confirmed, plurality=plurality))
    require(all(any(r[k] for r in results) for k in STRATEGIES), "empty schedule")
    return results


def save_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    parser = argparse.ArgumentParser()
    parser.add_argument("--early-sha", required=True)
    args = parser.parse_args()
    inputs = {**PINS, "support/Earlier.csv": args.early_sha.lower()}
    for name, pin in inputs.items():
        require(digest(BASE / name) == pin, "input mismatch " + name)
    names = set(json.loads((BASE / "Freeze.json").read_bytes())["rules"]) | {"original"}
    ideas = sorted(n for n in names if n.startswith("ideas/"))
    require(len(ideas) == 8 and len(names) == 25, "wrong panel size")
    early = derive("early", {*ideas, WEEK, "original"}, ideas)
    later = derive("later", names, ideas)
    proposals = [dict(rule=key, decision_utc=r["decision_utc"], symbol=r[key])
                 for key in STRATEGIES[1:] for r in later]
    require(all(digest(BASE / n) == sha for n, sha in inputs.items()), "changed raw input")
    save_csv(HERE / "Choices.csv", early + later)
    save_csv(HERE / "Later.csv", proposals)
    receipt = dict(inputs=inputs, freeze_sha256=digest(Path(__file__)),
                   choices_sha256=digest(HERE / "Choices.csv"), later_sha256=digest(HERE / "Later.csv"),
                   counts={p: {s: sum(bool(r[s]) for r in data) for s in STRATEGIES}
                           for p, data in (("early", early), ("later", later))},
                   decisions=len(early) + len(later), raw_entries=len(early) * 10 + len(later) * 25)
    (HERE / "Frozen.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
