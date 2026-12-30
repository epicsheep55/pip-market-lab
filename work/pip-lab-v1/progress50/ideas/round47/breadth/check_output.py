"""Check the frozen record, column order and internal consistency after selection."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from hashlib import file_digest
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SYMBOLS = "BNB BTC ETH SOL TAO XRP ZEC".split()
PIN = "fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf"


def confirm(name, digest):
    with (ROOT / name).open("rb") as fp:
        assert file_digest(fp, "sha256").hexdigest() == digest


def main():
    confirm("Freeze.json", PIN)
    report = json.loads((ROOT / "Receipt.json").read_bytes())
    assert report["freeze"] == PIN and report["missing"] == report["duplicates"] == 0
    for name, value in report["files"].items():
        confirm(name, value)
    with (ROOT / "Choices.csv").open(newline="") as fp:
        r = csv.DictReader(fp)
        assert r.fieldnames == ["decision", "kucoin", "binance"]
        choices = list(r)
    assert len(choices) == 1948
    counts = Counter()
    start = datetime(2025, 8, 1, tzinfo=UTC)
    with (ROOT / "Ranks.csv").open(newline="") as fp:
        r = csv.DictReader(fp)
        assert r.fieldnames == ["feed", "decision", "rising", "down_hours", *SYMBOLS, "maximum", "ties", "winner"]
        for feed in ("kucoin", "binance"):
            symbols = []
            for i, choice in enumerate(choices):
                row = next(r)
                t = start + timedelta(hours=i * 6)
                assert row["decision"] == choice["decision"] == t.strftime("%Y-%m-%dT%H:%MZ")
                assert row["feed"] == feed and row["winner"] == choice[feed]
                up, down, maximum, ties = map(int, (row["rising"], row["down_hours"], row["maximum"], row["ties"]))
                scores = [(int(row[s]), s) for s in SYMBOLS]
                assert 0 <= up <= 7 and 0 <= down <= 24 and all(0 <= x <= down for x, _ in scores)
                assert sum(x for x, _ in scores) <= 3 * down
                leader, runner = sorted(scores, reverse=True)[:2]
                assert maximum == leader[0] and ties == sum(x == maximum for x, _ in scores)
                assert choice[feed] == (leader[1] if up > 3 and leader[0] > runner[0] else "")
                symbols.append(choice[feed])
                counts[feed, "all"] += 1
                counts[feed, "positive_ties"] += int(maximum > 0 and ties > 1)
                counts[feed, "zero"] += int(maximum == 0)
            for window, sample in (("full", symbols), ("restart", symbols[-488:])):
                assert Counter(s for s in sample if s) == report["counts"][feed + "|" + window]["symbols"]
        assert next(r, None) is None
    print(counts)


if __name__ == "__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3,12)
    main()
