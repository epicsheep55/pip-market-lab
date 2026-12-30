"""Verify existing matched daily event sequences without choosing or pricing trades."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re


_ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "source/Reviews.csv": "cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
    "source/Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
    "source/Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
}
_START = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}
_END = datetime.fromisoformat("2026-12-01T00:00Z")
_H = timedelta(hours=1)
_KEYS = tuple(f"{w}|{f}|{m}" for w in _START for f in ("kucoin", "binance") for m in ("0", "200"))


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _hour(value):
    _require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:00Z", value), "Invalid UTC hour")
    return datetime.fromisoformat(value)


def _read():
    cases = {key: {"Reviews": [], "Sales": [], "Accounts": []} for key in _KEYS}
    for name, pin in SOURCES.items():
        path = _ROOT / name
        _require(path.resolve() == path and path.is_relative_to(_ROOT), "Unexpected source path")
        data = path.read_bytes()
        _require(sha256(data).hexdigest() == pin, "Source changed: " + name)
        for row in csv.DictReader(StringIO(data.decode("ascii")), strict=True):
            if row["mode"] != "daily" or row["signal"] != row["execution"]:
                continue
            key = "|".join((row["window"], row["signal"], row["micro"]))
            if key in cases:
                cases[key][path.stem].append(row)
    return cases


def _busy(decision, prior_exit):
    return prior_exit is not None and decision <= prior_exit


def _audit(key, case):
    def check(ok, reason):
        _require(ok, key + " " + reason)

    reviews, sales, accounts = case["Reviews"], case["Sales"], case["Accounts"]
    check(len(accounts) == 1, "account absent or duplicated")
    account = accounts[0]
    check(account["missing"] == account["unresolved"] == account["extensions"] == "0",
          "missing, unresolved or extended positions")
    start = _hour(_START[key.split("|")[0]])
    check(len(reviews) == (_END - start) // (6 * _H), "incomplete review calendar")
    statuses = Counter()
    previous_exit = None
    seen = set()
    for n, review in enumerate(reviews):
        d = _hour(review["decision"])
        check(d == start + n * 6 * _H, "duplicate, missing or reordered decision")
        status, symbol = review["status"], review["symbol"]
        check(status in ("blank", "busy", "close", "open", "bought", "late"), "unresolved review")
        check((status == "blank") == (symbol == ""), "inconsistent blank")
        statuses[status] += 1
        if d == previous_exit:
            statuses["sale_hour_reviews"] += 1
            statuses["sale_hour_picks"] += int(bool(symbol))
        # Blank reviews have no nomination. Every other review through exit is busy.
        blocked = bool(symbol) and _busy(d, previous_exit)
        check((status == "busy") == blocked, "busy state inconsistent with prior sale")
        if blocked or not symbol:
            continue
        check((status == "late") == (d + 25 * _H >= _END), "invalid late status")
        if status != "bought":
            continue
        check(len(seen) < len(sales), "purchase lacks a sale")
        sale = sales[len(seen)]
        check(sale["decision"] == review["decision"] and sale["symbol"] == symbol,
              "sale does not match the next purchase")
        entry, exit_at = _hour(sale["entry"]), _hour(sale["exit"])
        check(entry == d + _H and entry not in seen, "wrong entry lag or duplicate purchase")
        check(sale["extended"] == "0" and entry <= exit_at < _END, "extended or invalid holding")
        duration = exit_at - entry
        check((sale["reason"] == "time" and duration == 24 * _H)
              or (sale["reason"] == "stop" and duration < 24 * _H), "invalid sale reason or hour")
        check(Decimal(sale["settled"]).is_finite(), "missing settled balance")
        statuses[sale["reason"]] += 1
        seen.add(entry)
        previous_exit = exit_at
    check(len(seen) == len(sales) == int(account["sales"]), "missing, duplicate or unmatched sale")
    check(statuses["stop"] == int(account["stops"]), "stop count mismatch")
    check(statuses["close"] == int(account["refused_close"])
          and statuses["open"] == int(account["refused_open"]), "purchase refusal mismatch")
    check(Decimal(sales[-1]["settled"]) == Decimal(account["cash"]), "ending settlement mismatch")
    return dict(reviews=len(reviews), purchases=len(seen), sales=len(sales),
                timed=statuses["time"], stops=statuses["stop"], busy=statuses["busy"],
                sale_hour_reviews=statuses["sale_hour_reviews"], sale_hour_picks=statuses["sale_hour_picks"],
                blank=statuses["blank"], refused_close=statuses["close"], refused_open=statuses["open"],
                late=statuses["late"], extensions=int(account["extensions"]), missing=int(account["missing"]),
                unresolved=int(account["unresolved"]), duplicate_purchases=statuses["bought"] - len(seen))


def proof():
    return {key: _audit(key, case) for key, case in _read().items()}
