"""Aggregate the three frozen public adapters only. No calls, trading, raw exports or writes."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
DAY = "2026-12-30"
TEAMS = ("dataset", "opportunity", "execution")
API = run_path(str(HERE / "screen.py"))


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("Duplicate member")
    return d


def bad_num(s):
    raise ValueError(s)


def load(text):
    return json.loads(text, object_pairs_hook=unique, parse_constant=bad_num)


def records(directory):
    receipt = (directory/"source.json").read_bytes()
    contents = (directory/"rows.jsonl").read_bytes()
    meta = load(receipt)
    rows = [load(line) for line in contents.decode("utf8").splitlines()]
    assert type(meta["rows"]) is int and meta["rows"] == len(rows)
    assert meta["status"] in ("ok","partial","unavailable")
    if meta["status"] == "unavailable":
        assert not rows
    assert all(type(r) is dict and not r.get("synthetic") for r in rows)
    counts = Counter(r["price_kind"] for r in rows)
    dates = [r["asof"] for r in rows if API["iso"](r.get("asof"))]
    return rows, dict(receipt_sha256=sha256(receipt).hexdigest(), rows_sha256=sha256(contents).hexdigest(),
                      source=meta["source"], status=meta["status"], retrieved_utc=meta["retrieved_utc"],
                      rows=len(rows), earliest=min(dates,default=None), latest=max(dates,default=None),
                      by_kind=dict(sorted(Counter(r["kind"] for r in rows).items())),
                      stock_type_rows=sum(r.get("kind") in API["EQUITY"] for r in rows),
                      sector_named=sum(API["label"](r.get("sector")) is not None for r in rows),
                      current_date_rows=dates.count(DAY), other_dated_rows=len(dates)-dates.count(DAY),
                      date_unknown=len(rows)-len(dates), price_kinds=dict(sorted(counts.items())),
                      price_present=sum(API["amount"](r.get("price")) is not None for r in rows),
                      exact_day_close=sum(r.get("price_kind")=="close" and r.get("asof")==DAY
                                          and API["amount"](r.get("price")) is not None for r in rows),
                      prior_present=sum(API["amount"](r.get("prior")) is not None for r in rows))


def calculate():
    if not __debug__:
        raise RuntimeError("Assertions required")
    all_rows, receipts = [], {}
    for team in TEAMS:
        rows, receipts[team] = records(HERE.parent / team / "first")
        all_rows.extend(rows)
    report = API["screen"](all_rows,asof=DAY)
    summary = report["summary"]
    assert summary["rows"] == len(all_rows)
    assert summary["priced"] == sum(r["price_present"] for r in receipts.values())
    assert summary["ranked"] == len(report["watchlist"])
    for name in ("sectors","venues"):
        for key in ("rows","priced","comparable","ranked"):
            assert sum(s[key] for s in report[name]) == summary[key]
    for item in report["items"]:
        d = item["diagnostic"]
        if d["return_pct"] is not None:
            assert item["price_kind"] == "close" and item["asof"] == DAY
            assert API["amount"](item["price"]) and API["amount"](item["prior"])
            assert 1 <= d["gap_days"] <= 7 and d["age_days"] == 0
        if d["rank"] is not None:
            assert d["return_pct"] is not None and not d["reasons"]
            assert d["representative"] and d["peer_count"] >= 2
    kinds = Counter((r["country"], r["venue"], r["kind"]) for r in all_rows)
    groups = [dict(country=c, venue=v, kind=k, rows=count)
              for (c,v,k),count in sorted(kinds.items(),key=lambda p:tuple(x or "" for x in p[0]))]
    return dict(asof=DAY, sources=receipts, summary=summary, venues=report["venues"],
                sectors=report["sectors"], by_venue_kind=groups)


if __name__ == "__main__":
    print(json.dumps(calculate(), indent=2))
