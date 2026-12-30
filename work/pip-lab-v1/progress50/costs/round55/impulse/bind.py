"""PIP-410. Authenticate only the three ledgers covered by the PIP-400 release."""
from collections import Counter
from csv import DictReader
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


RELEASE = "1a85be6d56c9410f69603f4da1861591fbdfef46bcc93e06aa5428558b328de6"
KEY = ["window", "feed", "micro"]
HEADERS = {
    "Accounts": KEY + ("sales cash no_best no_asset top positive stops gross cost drawdown no_zec "
                       "best_decision best_net coin_net fixed other_cost missing unresolved refused_close "
                       "refused_open problem remaining_cash outstanding_debit reviews blank busy late "
                       "assessed tight first_tight min_cap last_entry min_possible_debit below_floor "
                       "first_below").split(),
    "Reviews": KEY + "decision symbol status available cap close_units open_units refusal".split(),
    "Sales": KEY + "decision symbol entry units buy debit exit reason sell credit net gross cap settled".split(),
}
CASES = frozenset(product(("full", "restart"), ("kucoin", "binance"), ("0", "200", "600", "30000")))
SIZES = {"Accounts":16, "Reviews":19488, "Sales":1191}
NAMES = frozenset("BNB BTC ETH SOL TAO XRP ZEC".split())


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _pinned(data, pin):
    _need(sha256(data).hexdigest() == pin, "Unexpected PIP-400 digest")
    return data


def _manifest(release):
    _need(release["task"] == "PIP-400" and release["historical_only"] is True
          and release["live_authority"] is False and release["fresh_trades"] == 0,
          "Wrong historical scope")
    check = release["independent"]
    _need(check["missing"] == check["unresolved"] == 0, "Unresolved release")
    for name, size in SIZES.items():
        _need(release["rows"][name] == check[name.lower()] == size, "Record count mismatch")


def _table(raw, name, size):
    reader = DictReader(StringIO(raw.decode("utf-8"), newline=""), strict=True)
    _need(reader.fieldnames == HEADERS[name], f"Wrong {name} columns")
    rows = list(reader)
    _need(len(rows) == size and all(None not in r and None not in r.values() for r in rows),
          f"Missing or extra {name} rows or fields")
    return rows


def _calendar():
    end = datetime(2026, 12, 1, tzinfo=UTC)
    step = timedelta(hours=6)
    result = {}
    for label, year in (("full", 2025), ("restart", 2026)):
        start = datetime(year, 8, 1, tzinfo=UTC)
        result[label] = tuple((start+i*step).strftime("%Y-%m-%dT%H:%MZ")
                              for i in range((end-start)//step))
    return result


def _key(row):
    key = tuple(row.get(k) for k in KEY)
    _need(key in CASES, "Unknown case")
    return key


def _validate(accounts, reviews, sales, calendar):
    by_key = {_key(row):row for row in accounts}
    _need(len(accounts) == len(CASES) and by_key.keys() == CASES, "Missing or duplicate account")
    dates = {k:[] for k in CASES}
    bought = {}
    for row in reviews:
        case = _key(row)
        date, symbol = row["decision"], row["symbol"]
        _need(symbol == "" or symbol in NAMES, "Unknown review symbol")
        dates[case].append(date)
        if row["status"] == "bought":
            _need(symbol in NAMES, "Empty purchase symbol")
            bought[case, date] = symbol
    for case, account in by_key.items():
        _need(account["missing"] == account["unresolved"] == "0", "Incomplete original case")
        _need(tuple(dates[case]) == calendar[case[0]] and int(account["reviews"]) == len(dates[case]),
              "Missing, repeated, shifted or unordered decision")

    seen, entries = set(), set()
    counts = Counter()
    for row in sales:
        case = _key(row)
        key = (case, row["decision"])
        entry = (case, row["entry"])
        _need(key not in seen and entry not in entries and row["entry"] and row["exit"],
              "Duplicate or incomplete sale")
        _need(bought.get(key) == row["symbol"], "Sale and purchase disagree")
        seen.add(key)
        entries.add(entry)
        counts[case] += 1
    _need(seen == bought.keys(), "Missing sale for a recorded purchase")
    _need(all(counts[k] == int(a["sales"]) for k,a in by_key.items()), "Case sale count mismatch")


def load(prior: Path) -> list[list[dict[str, str]]]:
    release = json.loads(_pinned((prior/"Release.json").read_bytes(), RELEASE))
    _manifest(release)
    tables = []
    for name in ("Accounts", "Reviews", "Sales"):
        filename = name + ".csv"
        raw = _pinned((prior/filename).read_bytes(), release["files"][filename])
        tables.append(_table(raw, name, release["rows"][name]))
    _validate(*tables, _calendar())
    return tables


def tests():
    """Invented data only. Repeated dates across distinct account keys are valid."""
    calendar = _calendar()
    assert len(calendar["full"]) == 1948 and len(calendar["restart"]) == 488
    assert calendar["full"][-488:] == calendar["restart"]
    assert (calendar["full"][0], calendar["restart"][0], calendar["full"][-1]) == (
        "2025-08-01T00:00Z", "2026-08-01T00:00Z", "2026-11-30T18:00Z")
    fixture = dict(full=("a", "b"), restart=("b",))
    accounts, reviews, sales = [], [], []
    for case in sorted(CASES):
        scope = dict(zip(KEY, case, strict=True))
        accounts.append(dict(scope, reviews=str(len(fixture[case[0]])), sales="1", missing="0", unresolved="0"))
        if case[0] == "full":
            reviews.append(dict(scope, decision="a", status="blank", symbol=""))
        reviews.append(dict(scope, decision="b", status="bought", symbol="BTC"))
        sales.append(dict(scope, decision="b", entry="c", exit="d", symbol="BTC"))
    _validate(accounts, reviews, sales, fixture)
    manifest = dict(task="PIP-400", historical_only=True, live_authority=False, fresh_trades=0,
                    rows=SIZES, independent=dict(missing=0, unresolved=0,
                                                **{k.lower():v for k,v in SIZES.items()}))
    _manifest(manifest)
    data = (",".join(HEADERS["Reviews"]) + "\nfull,kucoin,0,a,,blank,8,,,,\n").encode("ascii")
    pin = sha256(data).hexdigest()
    parsed = _table(_pinned(data, pin), "Reviews", 1)
    assert parsed[0]["symbol"] == "" and all(type(v) is str for v in parsed[0].values())
    failures = [
        (_pinned, (data+b" ", pin)),
        (_manifest, (manifest | {"rows":SIZES | {"Sales":1190}},)),
        (_manifest, (manifest | {"live_authority":True},)),
        (_manifest, (manifest | {"independent":manifest["independent"] | {"missing":1}},)),
        (_table, (data.replace(b"decision", b"date"), "Reviews", 1)),
        (_table, (data, "Reviews", 2)),
        (_table, (data[:-2]+b"\n", "Reviews", 1)),
        (_validate, (accounts[1:], reviews, sales, fixture)),
        (_validate, ([accounts[1]]+accounts[1:], reviews, sales, fixture)),
        (_validate, (accounts, reviews[1:], sales, fixture)),
        (_validate, (accounts, [reviews[1]]+reviews[1:], sales, fixture)),
        (_validate, (accounts, reviews[1::-1]+reviews[2:], sales, fixture)),
        (_validate, (accounts, reviews, sales[1:], fixture)),
        (_validate, (accounts, reviews, sales+sales[:1], fixture)),
    ]
    for index, patch in ((0,dict(micro="400")), (0,dict(unresolved="1")), (0,dict(sales="2")),
                         (0,dict(reviews="1")), (1,dict(decision="shifted")), (1,dict(symbol="BAD")),
                         (2,dict(feed="other")), (2,dict(symbol="SOL")), (2,dict(decision="a")),
                         (2,dict(exit=""))):
        args = [accounts, reviews, sales, fixture]
        args[index] = [args[index][0] | patch] + args[index][1:]
        failures.append((_validate, tuple(args)))
    for index, (fn, args) in enumerate(failures):
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid synthetic fixture {index}")
    return 6 + len(failures)
