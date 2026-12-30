"""Settle only matching-feed daily records. Prices and gross gains are as published."""
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "source/Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "source/Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
}
GRID = set(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
START = D(8)
RATE = D("0.001")


def _require(ok, key, field):
    if not ok:
        raise ValueError(f"{key} mismatch in {field}")


def _rows(source):
    path = ROOT / source
    _require(path.resolve() == path, source, "path")
    raw = path.read_bytes()
    _require(sha256(raw).hexdigest() == SOURCES[source], source, "source pin")
    for row in csv.DictReader(StringIO(raw.decode("ascii")), strict=True):
        if row["mode"] != "daily" or row["signal"] != row["execution"]:
            continue
        key = row["window"], row["execution"], row["micro"]
        _require(key in GRID and None not in row and None not in row.values(), key, "matched case")
        yield key, row


def _number(row, field, key):
    text = row.get(field)
    _require(type(text) is str and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", text), key, field)
    return D(text)


def _book(key, state, row):
    """All checks precede posting. Gross is the retained pre-expense gain."""
    key_at = (*key, state["sales"] + 1)
    read = lambda field: _number(row, field, key_at)
    q, buy, sell = map(read, ("units", "buy", "sell"))
    _require(q > 0 and buy > 0 and sell > 0, key_at, "quantity or price")
    _require(row["extended"] == "0" and state["last"] < row["decision"] < row["entry"] <= row["exit"],
             key_at, "order or extension")
    fixed = D(key[2]) / 1_000_000
    purchase, proceeds = q * buy, q * sell
    debit, credit = purchase * (1+RATE) + fixed, proceeds * (1-RATE) - fixed
    _require(debit == read("debit"), key_at, "debit")
    _require(credit == read("credit"), key_at, "credit")
    net = credit - debit
    _require(net == read("net"), key_at, "net")
    gross = read("gross")
    price_effect = gross - (proceeds - purchase)
    commission = RATE * (purchase + proceeds)
    expense = price_effect + commission + 2*fixed
    _require(price_effect >= 0 and expense == gross - net, key_at, "expense")
    settled = state["cash"] - debit + credit
    _require(read("settled") == settled, key_at, "settled cash")
    state.update(last=row["exit"], sales=state["sales"]+1, cash=settled,
                 gross=state["gross"]+gross, cost=state["cost"]+expense,
                 debit=state["debit"]+debit, credit=state["credit"]+credit)


def _reconcile(accounts, sales):
    reports, books = {}, {}
    for key, record in accounts:
        _require(key not in reports, key, "duplicate")
        _require(record["missing"] == record["unresolved"] == record["extensions"] == "0",
                 key, "missing, unresolved or extended")
        reports[key] = record
        books[key] = dict(last="", sales=0, cash=START, gross=D(0), cost=D(0), debit=D(0), credit=D(0))
    _require(reports.keys() == GRID, "daily", "account coverage")
    for key, row in sales:
        _require(key in books, key, "sale without account")
        _book(key, books[key], row)
    cases = {}
    for key, state in books.items():
        row = reports[key]
        _require(str(state["sales"]) == row["sales"] and state["sales"] > 0, key, "sales count")
        _require(state["cash"] == START+state["gross"]-state["cost"]
                 == START+state["credit"]-state["debit"], key, "whole account")
        for field in ("cash", "gross", "cost"):
            _require(state[field] == _number(row, field, key), key, field)
        cases["|".join(key)] = dict(cash=row["cash"], gross=row["gross"], cost=row["cost"], sales=state["sales"])
    return cases


def proof():
    with localcontext() as ctx:
        ctx.prec = 50
        cases = _reconcile(_rows("source/Accounts.csv"), _rows("source/Sales.csv"))
    return dict(cases=cases, sale_rows=sum(r["sales"] for r in cases.values()),
                scope="Matched daily only. Restart and fee cases overlap. All amounts are modeled dollars.",
                explanation="Gross uses the recorded pre-expense gain. Net deducts the price adjustment, commission and fixed fee on each side. All four full cases gained after costs. All four restarts lost before costs.")
