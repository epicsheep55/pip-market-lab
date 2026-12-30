"""Audit existing PIP-388 restart identities. No new account or return calculation."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
import hashlib
from io import StringIO
from itertools import product
import json
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[3] / "ideas/round47"
RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
AGREEMENT = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
PANELS = tuple(product(("kucoin", "binance"), ("0", "200")))
START = "2026-08-01T00:00Z"
STOP = "2026-12-01T00:00Z"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _read(name, expected):
    raw = (SOURCE / name).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == expected, "release mismatch: " + name)
    return raw.decode("utf-8-sig")


def _archive():
    release = json.loads(_read("Release.json", RELEASE))
    agreement = json.loads(_read("Agreement.json", AGREEMENT))
    _require(release["agreement"] == release["files"]["Agreement.json"] == AGREEMENT,
             "inconsistent published agreement")
    tables = {}
    for name in ("Sales.csv", "Reviews.csv", "Summary.csv", "Accounts.csv", "critic/BestMonth.csv"):
        pin = release["files"][name]
        if name in agreement["files"]:
            _require(pin == agreement["files"][name], "input hash disagreement")
        tables[name] = list(csv.DictReader(StringIO(_read(name, pin))))
    return release, agreement, tables


def _index(rows):
    by_time = {r["decision"]: r for r in rows}
    _require(len(by_time) == len(rows), "duplicate decision")
    return by_time


def _overlap(left, right):
    a, b = _index(left), _index(right)
    times = a.keys() & b.keys()
    buys = {t for t in times if (a[t]["symbol"], a[t]["entry"]) == (b[t]["symbol"], b[t]["entry"])}
    endpoints = {t for t in buys if a[t]["exit"] == b[t]["exit"]}
    lots = {t for t in endpoints if D(a[t]["units"]) == D(b[t]["units"])}
    money = ("buy", "sell", "credit", "debit", "net", "gross", "cap")
    return dict(decisions=len(times), buys=len(buys), endpoints=len(endpoints), lots=len(lots),
                terms=sum(a[t]["reason"] == b[t]["reason"] and
                          all(D(a[t][k]) == D(b[t][k]) for k in money) for t in lots))


def _pair(full, restart):
    last = [r for r in full if START <= r["exit"] < STOP]
    previous = [r for r in full if r["exit"] < START]
    offset = D(previous[-1]["settled"]) - D("8") if previous else D(0)
    a, b = _index(last), _index(restart)
    _require(a.keys() == b.keys(), "different purchased decisions")
    exact = level = 0
    for t, r in b.items():
        f = a[t]
        _require(START <= t <= r["entry"] <= r["exit"] < STOP, "sale outside restart bounds")
        _require(f["window"] == "full" and r["window"] == "restart", "wrong account")
        _require(f.keys() == r.keys() and all(f[k] == r[k] for k in f if k not in ("window", "settled")),
                 "different transaction fields")
        exact += 1
        gap = D(f["settled"]) - D(r["settled"])
        _require(gap == offset, "settled balance gap changed")
        level += gap == 0
    return dict(n=len(b), decision_matches=len(a.keys() & b.keys()), exact=exact,
                settled_matches=level, settled_offset=str(offset))


def _reviews(full, restart, sales):
    a = _index([r for r in full if START <= r["decision"] < STOP])
    b = _index(restart)
    expected = {(datetime(2026, 8, 1)+timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
                for h in range(0, 122*24, 6)}
    _require(a.keys() == b.keys() == expected, "incomplete restart review calendar")
    _require(all((a[t]["symbol"], a[t]["status"]) == (b[t]["symbol"], b[t]["status"])
                 for t in expected), "different review decisions")
    _require({t: r["symbol"] for t, r in b.items() if r["status"] == "bought"}
             == {s["decision"]: s["symbol"] for s in sales}, "review and sale disagreement")
    return dict(review_matches=len(expected),
                origin_label_differences=sum(a[t]["used"] != b[t]["used"] for t in expected))


def _panel(rows, key, window="restart"):
    return [r for r in rows if (r["feed"], r["micro"]) == key and r["window"] == window]


def analyze(cases):
    release, agreement, tables = _archive()
    _require(set(cases) == set(PANELS), "unexpected or absent full panel")
    sales, reviews = tables["Sales.csv"], tables["Reviews.csv"]
    restarts = {key: _panel(sales, key) for key in PANELS}
    out = {}
    for key, reset in restarts.items():
        feed, micro = key
        label = "|".join(key)
        _require(cases[key] == _panel(sales, key, "full"), "unverified full rows")
        record = _pair(cases[key], reset)
        record.update(_reviews(_panel(reviews, key, "full"), _panel(reviews, key), reset))
        record["other_fee"] = _overlap(reset, restarts[feed, "200" if micro == "0" else "0"])
        record["other_feed"] = _overlap(reset, restarts["binance" if feed == "kucoin" else "kucoin", micro])
        summary, = _panel(tables["Summary.csv"], key)
        account, = _panel(tables["Accounts.csv"], key)
        critic, = _panel(tables["critic/BestMonth.csv"], key)
        verified = agreement["comparisons"]["restart|" + label]
        _require(record["exact"] == int(summary["restart_repeated"]) == int(summary["sales"])
                 == int(account["sales"]) == verified["counts"]["bought"], "published count mismatch")
        _require(D(reset[-1]["settled"]) == D(account["cash"]) == D(summary["cash"])
                 and all(D(account[k]) == D(summary[k]) for k in ("no_best", "no_asset"))
                 and summary["best_month"] == critic["month"] == verified["best_month"]
                 and D(summary["no_month"]) == D(critic["no_month"]) == D(verified["no_month"]),
                 "published diagnostic mismatch")
        record["published"] = {k: summary[k] for k in ("cash", "no_best", "no_asset", "best_month", "no_month")}
        out[label] = record
    _require(sum(v["exact"] for v in out.values()) == release["restart_reused_sales"] == 96,
             "total overlap mismatch")
    return out
