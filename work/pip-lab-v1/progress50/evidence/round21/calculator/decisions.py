"""Create only the previously missing Binance idea ballots. No settlement is performed."""
import csv
import hashlib
import json
import runpy
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[1]
BASE = HERE.parents[2]
OLD = EVIDENCE / "calculator"
R7 = EVIDENCE / "round7/calculator"
sys.path.insert(0, str(OLD))
from calculate import TICKERS, digest, require
from transfer import verify as prior

START = datetime(2025, 8, 1)
RESTART = datetime(2026, 8, 1)
END = datetime(2026, 12, 1)
SHARED = tuple((START + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%MZ")
               for i in range(0, (END-START).days * 24, 6))
ACTIVE = {"full": SHARED, "restart": tuple(t for t in SHARED if t >= "2026-08-01")}
SOURCES = ("kucoin", "binance")
PINS = {
    BASE / "source/Plan.md": "c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    BASE / "transfer/Nominations.csv": "fba2bfc1b57aabf26a9a5bba1c31ea567ca9cae62e24988ce18866b8b22b68d4",
    BASE / "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2",
    R7 / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    OLD / "transfer/Checks.json": "27da2a873ba1ba1578e7aa73214516993a770d1bd375318867a0b71387155aec",
    OLD / "transfer/verify.py": "f60ca6b7646e098a8d6f5dad47230f8b8cf6acd142d8400f0f29c457b1b79874",
    OLD / "calculate.py": "d38533c0a0f9205b54d2cee8368db5e5f59d42d728678cb1c36a5f2158bf2e68",
}


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def signature(series):
    return hashlib.sha256(",".join(series).encode("ascii")).hexdigest()


def archived():
    for file, pin in PINS.items():
        require(digest(file) == pin, "changed input " + file.name)
    require(len(SHARED) == 1948 and len(ACTIVE["restart"]) == 488, "clock")
    raw = [x for x in read(R7 / "Choices.csv") if x["period"] == "later" and x["decision_utc"] < "2026-12-01"]
    require(tuple(x["decision_utc"] for x in raw) == SHARED, "KuCoin calendar")
    kucoin = [x["plurality"] for x in raw]
    past = json.loads((OLD / "transfer/Checks.json").read_bytes())["nominations_sha256"]
    old = {(k, rule): [] for k in ("shared_a", "shared_b") for rule in ("original", "robustness/omit_jump")}
    for x in read(BASE / "transfer/Nominations.csv"):
        k = x["period"], x["rule"]
        if k not in old:
            continue
        require(x["symbol"] in ("", *TICKERS) and x["decision_utc"] == SHARED[len(old[k])], "archive clock")
        old[k].append(x["symbol"])
    for (period, name), seq in old.items():
        require(len(seq) == len(SHARED) and signature(seq) == past[period][name], "archive identity")
    require([r["weekly"] for r in raw] == old["shared_a", "robustness/omit_jump"], "weekly check")
    return kucoin, old["shared_b", "original"], old["shared_b", "robustness/omit_jump"]


def ideas(original, pins):
    path = HERE / "BinanceIdeas.csv"
    guard = HERE / "Ballots.json"
    if not path.exists():
        require(not guard.exists(), "retained ballot file missing")
        tape = prior.archive()
        original_hour, end = prior.RANGES["shared_b"]
        require(end-original_hour == 6 * len(SHARED), "Binance clock")
        closes = {s: tuple(tape[s].closes[original_hour - 168:end]) for s in TICKERS}
        selectors = {n: runpy.run_path(str(BASE / n / "rule.py"))["choose"] for n in pins}
        results = []
        for i, t in enumerate(SHARED):
            history = {s: x[i*6:i*6+168] for s, x in closes.items()}
            require(all(len(x) == 168 for x in history.values()), "missing history")
            for name, pick in selectors.items():
                result = pick(history, original[i] or None)
                require(result is None or result in TICKERS, "invalid nomination")
                results.append(dict(rule=name, decision_utc=t, symbol=result or ""))
        write(path, results)
        guard.write_text(json.dumps(dict(sha256=digest(path), rows=len(results), rules=pins), indent=2) + "\n",
                         encoding="utf-8")
    receipt = json.loads(guard.read_bytes())
    require(receipt["sha256"] == digest(path) and receipt["rules"] == pins and receipt["rows"] == 15584,
            "ballot check")
    ballots = {n: [] for n in pins}
    for row in read(path):
        seq = ballots[row["rule"]]
        require(row["decision_utc"] == SHARED[len(seq)] and row["symbol"] in ("", *TICKERS), "ballot clock")
        seq.append(row["symbol"])
    require(all(len(x) == 1948 for x in ballots.values()), "short ballots")
    return ballots


def vote(values):
    counts = Counter(v for v in values if v)
    high = max(counts.values(), default=0)
    tops = [s for s, n in counts.items() if n == high and n >= 2]
    return tops[0] if len(tops) == 1 else ""


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    kucoin, original, weekly = archived()
    panel = json.loads((BASE / "Freeze.json").read_bytes())["rules"]
    pins = {k: h for k, h in panel.items() if k.startswith("ideas/")}
    require(len(pins) == 8 and all(digest(BASE / n / "rule.py") == pin for n, pin in pins.items()), "selector pin")
    raw = ideas(original, pins)
    binance = [vote([weekly[i], *(x[i] for x in raw.values())]) for i in range(len(SHARED))]
    choices = [dict(decision_utc=t, kucoin=k, binance=b) for t, k, b in zip(SHARED, kucoin, binance, strict=True)]
    write(HERE / "Choices.csv", choices)
    overlap = []
    for window, times in ACTIVE.items():
        period = choices[-len(times):]
        require(tuple(x["decision_utc"] for x in period) == times, "restart overlap")
        left, right = ({(x["decision_utc"], x[s]) for x in period if x[s]} for s in SOURCES)
        conflicts = sum(bool(x["kucoin"] and x["binance"]) and x["kucoin"] != x["binance"] for x in period)
        overlap.append(dict(window=window, reviews=len(times), kucoin=len(left), binance=len(right),
                            common=len(left & right), conflicts=conflicts, union_pairs=len(left | right),
                            union_reviews=len(left | right)-conflicts,
                            kucoin_only=len(left-right)-conflicts, binance_only=len(right-left)-conflicts))
    write(HERE / "Overlap.csv", overlap)
    lock = dict(new_ballots=15584, archived_original_weekly=3896, kucoin_reused=len(kucoin),
                schedules={s: signature([x[s] for x in choices]) for s in SOURCES}, overlap=overlap,
                inputs={f.relative_to(BASE).as_posix(): pin for f, pin in PINS.items()},
                source_sha256=digest(HERE / "decisions.py"),
                outputs={k: digest(HERE / k) for k in ("Ballots.json", "BinanceIdeas.csv", "Choices.csv", "Overlap.csv")})
    (HERE / "Frozen.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(lock, indent=2))


if __name__ == "__main__":
    main()
