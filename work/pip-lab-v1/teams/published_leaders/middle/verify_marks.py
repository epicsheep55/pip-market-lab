"""Check the transcribed slots and independent year-end marks. No trading or I/O beyond local files."""
import csv
import hashlib
import json
import sys
from datetime import date
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent


def rows(path):
    with (HERE / path).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def sha(path):
    return hashlib.sha256((HERE / path).read_bytes()).hexdigest()


def check():
    assert sys.version_info[:2] == (3, 12)
    lock = json.loads((HERE / "SelectionLock.json").read_text(encoding="utf-8"))
    assert lock["sha256"] == sha("Selections.csv")
    assert lock["plan_sha256"] == sha("../Plan.md")
    selected, outcomes, extra = [rows(f) for f in ("Selections.csv", "Outcomes.csv", "Comparisons.csv")]
    assert len(selected) == len(outcomes) == len(extra) == 15
    marks = {}
    for rec in rows("Marks.csv"):
        ticker, end = rec["ticker"], date.fromisoformat(rec["date"])
        assert (end.month, end.day) == (12, 31)
        assert (ticker, end.year) not in marks and "www.sec.gov/" in rec["source"]
        value = D(rec["mark"])
        if rec["shares"]:
            quantity = int(rec["shares"])
            gross = D(rec["fund_usd"])
            assert (gross / quantity).quantize(D(".01")) == value
            assert abs(gross - quantity * value) <= D(".50")
        else:
            assert (ticker, end.year, value) == ("PYPL", 2021, D("188.58"))
        marks[ticker, end.year] = value
    used, tickers = set(), set()
    for idx, (sel, key, alt) in enumerate(zip(selected, outcomes, extra, strict=True)):
        year, rank, name = int(sel["signal_year"]), int(sel["rank"]), sel["ticker"]
        assert (year, rank) == (2018 + idx // 5, idx % 5 + 1)
        assert all(sel[f] == key[f] for f in ("signal_year", "rank", "ticker"))
        assert (name, str(year)) == (alt["ticker"], alt["signal_year"])
        assert (name, year) not in tickers
        tickers.add((name, year))
        assert date(year, 12, 1) <= date.fromisoformat(sel["as_of"]) <= date.fromisoformat(sel["published"]) <= date(year, 12, 29)
        px0, px1 = marks[name, year], marks[name, year + 1]
        used.update(((name, year), (name, year + 1)))
        split = int(alt["split"])
        assert split == (4 if name == "NVDA" else 1)
        market = 100 * (px1 * split / px0 - 1)
        half = D(key["precision"]) / 2
        if key["method"] == "annual":
            base = D(key["percent"])
            low, high = base - half, base + half
        else:
            assert key["method"] in ("graph", "ratio")
            v0, v1 = D(key["start"]), D(key["end"])
            if key["method"] == "ratio":
                assert (px0, px1) == (v0, v1)
            base = 100 * (v1 / v0 - 1)
            low = 100 * ((v1 - half) / (v0 + half) - 1)
            high = 100 * ((v1 + half) / (v0 - half) - 1)
        other = D(alt["alternate_pct"])
        tolerance = D(".25")
        gap = max(low - other, other - high, D(0))
        assert gap <= tolerance, (name, year, gap)
        if D(alt["distributions_per_end_share"]) == 0:
            assert low - tolerance <= market <= high + tolerance, (name, year, market)
        else:
            assert base > market, (name, year, market)
        print(f"{name:4s} {year+1}   {base:+10.5f}%   bounds {low:+10.5f} {high:+10.5f}   price {market:+10.5f}   check {other:+10.5f}")
    assert set(marks) == used and len(marks) == 29
    print("Checked 15 slots, 29 distinct marks and 15 alternate comparisons.")


if __name__ == "__main__":
    check()
