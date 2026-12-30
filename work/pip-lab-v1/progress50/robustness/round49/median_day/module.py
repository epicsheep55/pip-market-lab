"""Independently reconcile PIP-388 settlement and available cash across UTC windows."""
from calendar import monthrange
from collections import Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas/round47"
RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
AGREEMENT = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
MONTHS = tuple(f"2025-{i:02}" for i in range(8, 13)) + tuple(f"2026-{i:02}" for i in range(1, 12))
CELLS = tuple(product(("kucoin", "binance"), ("0", "200")))


def _pin(name, digest):
    data = (BASE / name).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"changed archive: {name}")
    return data


def _inputs():
    release = json.loads(_pin("Release.json", RELEASE))
    pins = release["files"]
    if pins["Agreement.json"] != AGREEMENT or release["agreement"] != AGREEMENT:
        raise ValueError("wrong PIP-388 agreement")
    _pin("Agreement.json", AGREEMENT)
    return pins


def _groups(pins, name):
    result = {k: [] for k in CELLS}
    for row in csv.DictReader(StringIO(_pin(name, pins[name]).decode("utf-8-sig"))):
        if row["window"] == "full":
            result[row["feed"], row["micro"]].append(row)
    return result


def _records(rows, reviews, months):
    first = datetime.fromisoformat(months[0] + "-01")
    clock = [first + timedelta(hours=i*6) for i in range(sum(
        monthrange(*map(int, m.split("-")))[1] * 4 for m in months))]
    if len(reviews) != len(clock):
        raise ValueError("review count incomplete")
    counts = {m: Counter() for m in months}
    bought = {}
    for t, r in zip(clock, reviews):
        d, status = r["decision"], r["status"]
        if (d != t.strftime("%Y-%m-%dT%H:00Z") or status not in ("blank", "close", "open", "busy", "late", "bought")
                or bool(r["symbol"]) != (status != "blank")):
            raise ValueError("misaligned review or missing status")
        counts[d[:7]][status] += 1
        if status == "bought":
            bought[d] = r["symbol"]
    previous, balance = "", D(8)
    for row in rows:
        start, end = row["entry"], row["exit"]
        debit, credit = D(row["debit"]), D(row["credit"])
        decision = row["decision"]
        if (bought.pop(decision, None) != row["symbol"] or start[:7] not in counts or end[:7] not in counts
                or not previous < decision < start <= end or debit <= 0 or credit <= 0
                or credit - debit != D(row["net"])):
            raise ValueError("inconsistent settlement")
        balance += credit - debit
        if balance != D(row["settled"]):
            raise ValueError("settled balance mismatch")
        previous = end
    if bought:
        raise ValueError("purchase without settlement")
    return counts, balance


def _cash_before(rows, boundary):
    # Events on a boundary belong to the month beginning at that instant.
    cash, locked, token = D(8), D(0), ""
    for row in rows:
        if row["entry"] >= boundary:
            break
        cash -= D(row["debit"])
        if row["exit"] < boundary:
            cash += D(row["credit"])
        else:
            if token:
                raise ValueError("overlapping carried positions")
            token, locked = row["symbol"], D(row["debit"])
    return cash, locked, token


def _check_month(rows, record, counts, start, end):
    opening, incoming, sym_in = _cash_before(rows, start)
    closing, outgoing, sym_out = _cash_before(rows, end)
    purchases = [r for r in rows if start <= r["entry"] < end]
    sales = [r for r in rows if start <= r["exit"] < end]
    net = sum((D(r["credit"]) - D(r["debit"]) for r in sales), D(0))
    days = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days
    signals, idle = counts.total() - counts["blank"], not purchases and not sym_in
    checks = dict(days=days, reviews=counts.total(), signals=signals, refused_close=counts["close"],
                  refused_open=counts["open"], busy=counts["busy"], late=counts["late"],
                  buys=len(purchases), sales=len(sales), net=net, cash_start=opening, cash_end=closing,
                  debits=sum((D(r["debit"]) for r in purchases), D(0)),
                  credits=sum((D(r["credit"]) for r in sales), D(0)),
                  debit_in=incoming, debit_out=outgoing, carried_in=sym_in, carried_out=sym_out,
                  no_signals=int(not signals), no_buys=int(not purchases), no_sales=int(not sales),
                  fully_idle=int(idle), active_no_sales=int(not idle and not sales),
                  active_loss=int(not idle and net < 0))
    if (closing - opening != net + incoming - outgoing or closing - opening != checks["credits"] - checks["debits"]
            or counts.total() != 4 * days or set(checks) != {k[4:] for k in record if k.startswith("new_")}):
        raise ValueError("cash, calendar or schema mismatch")
    for name, value in checks.items():
        raw = record["new_" + name]
        if (raw if isinstance(value, str) else D(raw)) != value:
            raise ValueError(f"{start} inconsistent new_{name}")


def _window(months):
    if len(months) != 4:
        raise ValueError("four complete months required")
    for a, b in zip(months, months[1:]):
        if (D(a["new_cash_end"]) != D(b["new_cash_start"])
                or D(a["new_debit_out"]) != D(b["new_debit_in"])
                or a["new_carried_out"] != b["new_carried_in"]):
            raise ValueError("window cash or position discontinuity")
    values = [D(r["new_net"]) for r in months]
    net = sum(values)
    delta = D(months[-1]["new_cash_end"]) - D(months[0]["new_cash_start"])
    carry_in, carry_out = D(months[0]["new_debit_in"]), D(months[-1]["new_debit_out"])
    if delta != net + carry_in - carry_out:
        raise ValueError("window cash reconciliation failed")
    return dict(n=sum(int(r["new_sales"]) for r in months), net=format(net, "f"),
                up_months=sum(v > 0 for v in values), cash_change=format(delta, "f"),
                debit_in=format(carry_in, "f"), debit_out=format(carry_out, "f"))


def analyze(cases):
    if cases.keys() != set(CELLS):
        raise ValueError("expected four full accounts")
    pins = _inputs()
    tables, reviews, accounts = (_groups(pins, f + ".csv") for f in ("Monthly", "Reviews", "Accounts"))
    starts = [m + "-01T00:00Z" for m in (*MONTHS, "2026-12")]
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for key in CELLS:
            rows, table = cases[key], tables[key]
            if tuple(r["month"] for r in table) != MONTHS:
                raise ValueError("monthly coverage incomplete")
            counts, cash = _records(rows, reviews[key], MONTHS)
            account, = accounts[key]
            if (int(account["missing"]) or int(account["unresolved"]) or D(account["outstanding_debit"])
                    or int(account["sales"]) != len(rows) or D(account["cash"]) != cash):
                raise ValueError("incomplete or unreconciled account")
            for i, month in enumerate(MONTHS):
                _check_month(rows, table[i], counts[month], starts[i], starts[i+1])
            result["|".join(key)] = {m: _window(table[i:i+4]) for i, m in enumerate(MONTHS[:-3])}
    return result
