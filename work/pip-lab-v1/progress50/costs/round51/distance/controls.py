"""Compare PIP-400 controls with PIP-388 under the caller's sealed file hashes."""
from collections import Counter
import csv
from decimal import Decimal
from itertools import product


CASES = set(product(("full", "restart"), ("kucoin", "binance"), (0, 200)))
IDENTITY = ("window", "feed", "micro")
COUNTS = set("micro sales missing unresolved positive stops refused_close refused_open".split())
TEXT = set("window feed top problem decision symbol status entry exit reason".split())
ACCOUNT = IDENTITY + tuple(("sales cash no_best no_asset top missing unresolved positive stops gross "
                            "cost drawdown refused_close refused_open no_zec outstanding_debit "
                            "remaining_cash problem").split())
REVIEW = IDENTITY + ("decision", "symbol", "status")
SALE = IDENTITY + tuple(("decision symbol entry exit reason units buy sell debit credit net gross "
                         "settled cap").split())
USAGE = REVIEW + ("cap",)
FORCED = ("blank", "busy", "late")


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _read(path, fields, ignored):
    """Discard only the unavailable baselines and non-economic cache labels."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        _require(set(headers) == set(fields) | set(ignored) and len(headers) == len(set(headers)),
                 "Unexpected headings in " + path.name)
        records = []
        for row in reader:
            _require(None not in row and None not in row.values(), "Incomplete " + path.name)
            records.append({k: int(row[k]) if k in COUNTS else row[k] if k in TEXT else Decimal(row[k])
                            for k in fields})
        return records


def _index(rows, fields):
    grouped = {}
    dated = "decision" in fields
    for row in rows:
        for field in fields:
            value = row[field]
            if field in COUNTS:
                _require(type(value) is int and value >= 0, "Expected integer " + field)
            elif field in TEXT:
                _require(type(value) is str, "Expected text " + field)
            else:
                _require(type(value) is Decimal and value.is_finite(), "Expected decimal " + field)
        case = tuple(row[k] for k in IDENTITY)
        key = case + (row["decision"],) if dated else case
        _require(case in CASES and key not in grouped, "Unexpected or duplicate control key")
        grouped[key] = row
    return grouped


def _compare(actual, saved, fields):
    left, right = _index(actual, fields), _index(saved, fields)
    _require(left.keys() == right.keys(), "Missing or additional control record")
    for key, row in left.items():
        for field in fields:
            if row[field] != right[key][field]:
                raise ValueError(f"Changed {field} at {key}")
    return left


def _match(accounts, reviews, sales, previous, calendar, ledger, usage):
    books = _compare(accounts, previous, ACCOUNT)
    dates = _compare(reviews, calendar, REVIEW)
    lots = _compare(sales, ledger, SALE)
    checks = _index(usage, USAGE)
    _require({key[:3] for key in dates} == set(books), "Mismatched account calendar")
    statuses = Counter()
    funding, bought = set(), set()
    per_case = Counter()
    for key, row in dates.items():
        status, cap = row["status"], row["cap"]
        statuses[status] += 1
        per_case[key[:3], status] += 1
        if status in FORCED:
            _require(type(cap) is str and cap == "", "Forced review with a cap")
            continue
        _require(status in ("close", "open", "bought") and key in checks, "Missing funded check")
        funding.add(key)
        prior = checks[key]
        _require(prior["status"] == ("ok" if status == "bought" else status)
                 and row["symbol"] == prior["symbol"] and bool(row["symbol"]),
                 "Conflicting usage status or symbol")
        _require(type(cap) is Decimal and cap.is_finite() and cap == prior["cap"] > 0,
                 "Changed review cap")
        if status == "bought":
            bought.add(key)
            _require(key in lots and lots[key]["symbol"] == row["symbol"]
                     and lots[key]["cap"] == cap, "Sale and purchase disagree")
    _require(funding == checks.keys() and bought == lots.keys(), "Unmatched usage or sale")
    for key, row in books.items():
        _require(row["sales"] == per_case[key, "bought"]
                 and row["refused_close"] == per_case[key, "close"]
                 and row["refused_open"] == per_case[key, "open"], "Inconsistent gate counts")
    return dict(accounts=len(books), reviews=len(dates), sales=len(lots), caps=len(checks),
                forced=len(dates)-len(checks), close=statuses["close"], open=statuses["open"],
                bought=statuses["bought"])


def check(p, accounts, reviews, sales):
    base = p / "ideas" / "round47"
    previous = _read(base / "Accounts.csv", ACCOUNT, ("passive", "control"))
    calendar = _read(base / "Reviews.csv", REVIEW, ("used",))
    ledger = _read(base / "Sales.csv", SALE, ())
    usage = _read(base / "retest" / "Usage.csv", USAGE,
                  ("used", "stock_prior", "shared_prior", "shared_origin", "calculated", "repeated"))
    _require({tuple(r[k] for k in IDENTITY) for r in previous} == CASES, "Control coverage")
    return _match(accounts, reviews, sales, previous, calendar, ledger, usage)


def tests():
    """Only synthetic tables. Do not touch historical controls before sealing."""
    from copy import deepcopy
    case = dict(window="full", feed="kucoin", micro=0)
    sample = dict(case, sales=1, cash=Decimal("7.98901"), no_best=Decimal("7.98901"),
                  no_asset=Decimal("7.98901"), top="", missing=0, unresolved=0, positive=0,
                  stops=1, gross=Decimal("-0.006"), cost=Decimal(".00499"), drawdown=Decimal(".01099"),
                  refused_close=1, refused_open=1, no_zec=Decimal("7.98901"), outstanding_debit=Decimal(0),
                  remaining_cash=Decimal("7.98901"), problem="")
    cap = Decimal(".62")
    clocks = [dict(case, decision=f"2025-09-{i:02d}T00:00Z", symbol="" if s == "blank" else "TEST",
                   status=s, cap="" if s in FORCED else cap, extra="not compared")
              for i, s in enumerate(("blank", "close", "open", "bought", "busy", "late"), 1)]
    before = [{k: r[k] for k in REVIEW} for r in clocks]
    uses = [dict(r, status="ok" if r["status"] == "bought" else r["status"])
            for r in clocks if r["status"] not in FORCED]
    lot = dict(case, decision=clocks[3]["decision"], symbol="TEST", entry="2025-09-04T01:00Z",
               exit="2025-09-04T01:00Z", reason="stop", units=Decimal("1"), buy=Decimal(".5"),
               sell=Decimal(".49"), debit=Decimal(".5005"), credit=Decimal(".48951"),
               net=Decimal("-.01099"), gross=Decimal("-.006"), settled=Decimal("7.98901"), cap=cap)
    inputs = ([sample], clocks, [lot], [sample.copy()], before, [lot.copy()], uses)
    assert _match(*inputs) == dict(accounts=1, reviews=6, sales=1, caps=3, forced=3,
                                  close=1, open=1, bought=1)
    changes = (
        (0, 0, "cash", Decimal("7.989011")), (0, 0, "sales", True), (0, 0, "top", "TEST"),
        (1, 0, "cap", Decimal(0)), (1, 1, "cap", Decimal(".619999")),
        (1, 2, "cap", ""), (1, 3, "cap", ".62"), (1, 4, "status", "blank"),
        (1, 5, "decision", "2025-09-06T06:00Z"), (2, 0, "units", Decimal("1.000001")),
        (2, 0, "exit", "2025-09-04T02:00Z"), (2, 0, "settled", Decimal("7.98902")),
        (2, 0, "cap", Decimal(".60")), (6, 0, "status", "open"), (6, 1, "symbol", "OTHER"),
        (6, 2, "cap", Decimal(".63")), (1, 3, "micro", 600),
    )
    count = 1
    for group, index, field, value in changes:
        modified = deepcopy(inputs)
        modified[group][index][field] = value
        try:
            _match(*modified)
        except ValueError:
            count += 1
        else:
            raise AssertionError((group, index, field))
    for group in (0, 1, 2, 6):
        for duplicate in (False, True):
            modified = deepcopy(inputs)
            if duplicate:
                modified[group].append(modified[group][0].copy())
            else:
                modified[group].pop()
            try:
                _match(*modified)
            except ValueError:
                count += 1
            else:
                raise AssertionError((group, duplicate))
    return count
