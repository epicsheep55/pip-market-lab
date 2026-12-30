"""PIP-382. Select archived, same-feed daily records without changing CSV values."""
from csv import DictReader
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


RECEIPT = "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9"
EVIDENCE = "5860dbc99db777c71d673382b16b309d74e8b8fe5455faa828e8ebd77f11a49d"
FEEDS = ("kucoin", "binance")
SCOPE = tuple(product(("full", "restart"), FEEDS, FEEDS, ("daily", "continuation"), ("0", "200")))
INDEX = "window signal execution mode micro".split()
HEADERS = {
    "Accounts": INDEX + ("sales cash passive no_best no_asset top drawdown positive stops extensions "
                         "gross cost no_zec missing unresolved refused_close refused_open").split(),
    "Sales": INDEX + ("decision symbol entry exit reason units buy sell debit credit net gross "
                      "settled extended cap").split(),
}


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _pinned(blob, pin):
    _need(sha256(blob).hexdigest() == pin, "Changed source digest")
    return blob


def _csv(blob, table, size):
    reader = DictReader(StringIO(blob.decode("utf-8"), newline=""), strict=True)
    _need(reader.fieldnames == HEADERS[table], "Different CSV schema")
    rows = list(reader)
    _need(len(rows) == size, "Receipt row count mismatch")
    return rows


def _scope(row):
    key = tuple(row.get(k) for k in INDEX)
    _need(key in SCOPE and None not in row and all(type(v) is str for v in row.values()),
          "Malformed row or unknown scope")
    return key


def _daily(key):
    window, signal, execution, mode, fee = key
    return "|".join((window, signal, fee)) if signal == execution and mode == "daily" else None


def _match(account, trades, evidence):
    # Reconcile the recorded amounts. No repricing, new orders or changed calendar.
    cash = D(8)
    best = gross = D(0)
    stops = wins = 0
    by_coin = {}
    previous = ""
    for row in trades:
        _need(row["extended"] == "0" and row["reason"] in ("time", "stop")
              and previous < row["decision"] < row["entry"] <= row["exit"],
              "Repeated, extended or unordered daily sale")
        previous = row["exit"]
        net = D(row["net"])
        cash += net
        gross += D(row["gross"])
        _need(net == D(row["credit"]) - D(row["debit"]) and cash == D(row["settled"]),
              "Inconsistent recorded settlement")
        best = max(best, net)
        stops += row["reason"] == "stop"
        wins += net > 0
        symbol = row["symbol"]
        by_coin[symbol] = by_coin.get(symbol, D(0)) + net
    gain = max([D(0), *by_coin.values()])
    top = min((s for s, n in by_coin.items() if n == gain and gain > 0), default="")
    counts = dict(sales=len(trades), stops=stops, missing=0, unresolved=0)
    _need(account["extensions"] == "0" and int(account["positive"]) == wins, "Daily count mismatch")
    _need(account["top"] == top == evidence["top"], "Leading symbol mismatch")
    for field, value in counts.items():
        _need(account[field] == str(value) and type(evidence[field]) is int
              and evidence[field] == value, "Daily count mismatch: " + field)
    balance = dict(cash=cash, gross=gross, cost=gross + 8 - cash, no_asset=cash - gain,
                   no_best=cash - best, passive=D(account["passive"]))
    for field, value in balance.items():
        _need(value.is_finite() and D(account[field]) == value == D(evidence[field]),
              "Daily account mismatch: " + field)
    derived = dict(net=cash-8, best_sale=best, best_coin=gain,
                   net_without_best_sale=cash-8-best, net_without_best_coin=cash-8-gain)
    for field, value in derived.items():
        _need(D(evidence[field]) == value, "Daily evidence mismatch: " + field)


def _select(accounts, sales, evidence):
    keys = [_scope(a) for a in accounts]
    _need(len(keys) == len(SCOPE) and set(keys) == set(SCOPE), "Missing or duplicated account")
    expected = {_daily(k) for k in SCOPE if _daily(k)}
    _need(set(evidence) == expected, "Incomplete or unexpected evidence cases")
    selected, records = [], []
    groups = {k: [] for k in expected}
    for row in sales:
        key = _daily(_scope(row))
        if key:
            tagged = dict(row, feed=row["signal"])
            groups[key].append(tagged)
            records.append(tagged)
    with localcontext(prec=100):
        for account, key in zip(accounts, keys, strict=True):
            case = _daily(key)
            if case:
                _match(account, groups[case], evidence[case])
                selected.append(dict(account, feed=account["signal"]))
    return selected, records


def load(p: Path):
    folder = p / "source"
    receipt = json.loads(_pinned((folder / "Receipt.json").read_bytes(), RECEIPT))
    evidence = json.loads(_pinned((p / "evidence/round41/Cases.json").read_bytes(), EVIDENCE))
    tables = []
    for table in ("Accounts", "Sales"):
        name = table + ".csv"
        raw = _pinned((folder / name).read_bytes(), receipt["files"][name])
        tables.append(_csv(raw, table, receipt["sizes"][table]))
    return _select(*tables, evidence)


def tests():
    # No file access. All 32 possible scopes, each with one invented sale.
    accounts, sales, evidence = [], [], {}
    for values in SCOPE:
        key = dict(zip(INDEX, values, strict=True))
        accounts.append(dict(key, cash="8.01", passive="7.99", no_best="8", no_asset="8",
                             top="AAA", gross=".02", cost=".01", sales="1", positive="1",
                             extensions="0", stops="0", missing="0", unresolved="0"))
        sales.append(dict(key, decision="01", entry="02", exit="03", extended="0", reason="time",
                          symbol="AAA", debit=".50", credit=".51", net=".01", gross=".02", settled="8.01"))
    for window, feed, micro in product(("full", "restart"), FEEDS, ("0", "200")):
        evidence["|".join((window, feed, micro))] = dict(
            cash="8.01", passive="7.99", no_best="8", no_asset="8", sales=1, top="AAA",
            stops=0, gross=".02", cost=".01", net=".01", best_sale=".01", best_coin=".01",
            net_without_best_sale="0", net_without_best_coin="0", missing=0, unresolved=0)
    a, s = _select(accounts, sales, evidence)
    assert len(a) == len(s) == 8
    assert all(r["feed"] == r["signal"] == r["execution"] and r["mode"] == "daily" for r in a+s)
    assert all(type(v) is str for r in a+s for v in r.values())
    assert all("feed" not in row for row in accounts + sales)
    first = "full|kucoin|0"
    def changed(**values):
        return evidence | {first: evidence[first] | values}

    bad = [
        (accounts[1:], sales, evidence),
        ([accounts[1]] + accounts[1:], sales, evidence),
        ([accounts[0] | {"window":"other"}] + accounts[1:], sales, evidence),
        (accounts, sales[1:], evidence),
        (accounts, sales[:1]+sales, evidence),
        (accounts, [sales[0] | {"execution":"binance"}] + sales[1:], evidence),
        (accounts, [sales[0] | {"mode":"continuation"}] + sales[1:], evidence),
        (accounts, [sales[0] | {"micro":"300"}] + sales[1:], evidence),
        (accounts, [sales[0] | {"settled":"8.02"}] + sales[1:], evidence),
        (accounts, sales, {k:v for k,v in evidence.items() if k != first}),
        (accounts, sales, changed(sales=2)),
        (accounts, sales, changed(cash="8.00")),
        (accounts, sales, changed(gross=".03")),
        (accounts, sales, changed(cost=".00")),
        (accounts, sales, changed(no_asset="8.01")),
        (accounts, sales, changed(unresolved=1)),
    ]
    for i, args in enumerate(bad):
        try:
            _select(*args)
        except ValueError:
            continue
        raise AssertionError(f"Accepted malformed synthetic case {i}")
    try:
        _pinned(b"changed", sha256(b"original").hexdigest())
    except ValueError:
        pass
    else:
        raise AssertionError("Accepted changed synthetic digest")
    return 4 + len(bad) + 1
