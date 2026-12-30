"""Reconcile existing sale records for two historical studies. No orders or replay."""
import csv
from datetime import datetime, timezone
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TEAMS = HERE.parents[1]
OLD, NEW = "net_hold", "quantity_hold"
MILLION = D(10**6)


def read(study, name):
    with (TEAMS / study / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def original(r):
    return (r["window"], r["costs"], r["rule"]) == ("continuous", "standard", "baseline")


def timestamp(text):
    t = datetime.fromisoformat(text)
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def key(r):
    return r["symbol"].removesuffix("USDT"), timestamp(r["entry_utc"])


def normalize(rows, ledger, old):
    book = {}
    balance = D(8)
    for r in rows:
        symbol, entry = key(r)
        exit_time = timestamp(r["exit_utc"])
        assert timestamp("2025-08-01") <= entry <= exit_time < timestamp("2026-12-01")
        assert (symbol, entry) not in book
        money = lambda field: D(r[field + ("_usd" if old else "")])
        debit, credit = money("debit"), money("credit")
        net = credit - debit
        assert net == money("net")
        balance += net
        assert balance == money("settled")
        if old:
            # Original plan specifies binary64 price ratio and floor to a microdollar.
            p = int(money("principal") * MILLION)
            ratio = float(r["price_ratio"])
            assert debit * MILLION == p + 3100
            assert credit * MILLION == int(p * (9980 / 10000) ** 2 * ratio) - 3100
            gross = D(int(p * ratio) - p) / MILLION
            fixed = D("0.0062")
            variable = gross - net - fixed
        else:
            qty, buy, sell = (D(r[f]) for f in ("units", "buy", "sale"))
            assert debit == qty * buy * D("1.001") and credit == qty * sell * D(".999")
            gross = qty * (D(r["raw_exit"]) - D(r["raw_open"]))
            assert gross == money("gross")
            fixed = D(0)
            variable = money("adverse_and_ticks") + money("fees")
            assert variable == gross - net
        book[symbol, entry] = dict(exit_time=exit_time, gross=gross, net=net, costs=gross-net,
                                   fixed=fixed, variable=variable, debit=debit, credit=credit)
    amounts = total(book, book.keys())
    assert len(book) == int(ledger["sales"]) and int(ledger["reviews"]) == 1948
    assert balance == D(ledger["end_usd" if old else "cash"])
    for f in ("gross", "net", "debit", "credit"):
        k = (f + ("s_usd" if f in ("debit", "credit") else "_usd")) if old else f
        assert amounts[f] == D(ledger[k])
    if old:
        assert amounts["fixed"] == D(ledger["fixed_usd"])
        assert amounts["variable"] == D(ledger["proportional_usd"])
    else:
        for f in ("fees", "adverse_and_ticks"):
            assert sum(D(r[f]) for r in rows) == D(ledger[f])
    return book


def total(book, keys):
    fields = ("gross", "fixed", "variable", "costs", "net", "debit", "credit")
    return dict(sales=len(keys), **{f: sum(book[k][f] for k in keys) for f in fields})


def compare(a, b):
    gain, savings = b["gross"] - a["gross"], a["costs"] - b["costs"]
    assert gain + savings == b["net"] - a["net"]
    return dict(original=a, lot=b, change_gross=gain, cost_reduction=savings, change_net=gain+savings)


def review():
    small = [r for r in read(OLD, "Sales") if original(r)]
    old_ledger, = [r for r in read(OLD, "Accounts") if original(r)]
    lot = [r for r in read(NEW, "Sales") if r["case"] == "prior/10/lot"]
    full = [r for r in read(NEW, "Sales") if r["case"] == "all/10/lot"]
    new_ledger, = [r for r in read(NEW, "Accounts")
                   if (r["window"], r["adverse_bp"], r["kind"]) == ("prior", "10", "lot")]
    assert len(full) == 266 and len(lot) == 252
    assert [dict(r, case="all/10/lot") for r in lot] == full[:len(lot)]
    assert all(timestamp(r["entry_utc"]) >= timestamp("2026-12-01") for r in full[len(lot):])
    old, new = normalize(small, old_ledger, True), normalize(lot, new_ledger, False)
    common = old.keys() & new.keys()
    same_exit = sum(old[k]["exit_time"] == new[k]["exit_time"] for k in common)
    assert len(common) == 119 and same_exit == 118
    best = max(old, key=lambda k: old[k]["net"])
    assert best == max(new, key=lambda k: new[k]["net"])
    assert old[best]["exit_time"] == new[best]["exit_time"]
    assert D(new_ledger["cash"]) - new[best]["net"] == D(new_ledger["no_best"])
    return dict(
        input_hashes={f"{s}/{f}": sha256((TEAMS / s / f).read_bytes()).hexdigest()
                      for s in (OLD, NEW) for f in ("Plan.md", "Sales.csv", "Accounts.csv")},
        original_end=D(old_ledger["end_usd"]), lot_end=D(new_ledger["cash"]),
        all_rows=compare(total(old, old.keys()), total(new, new.keys())),
        shared_entries=compare(total(old, common), total(new, common)),
        shared_entries_with_same_exit=same_exit,
        distinct_entries=compare(total(old, old.keys()-common), total(new, new.keys()-common)),
        prefix_rows_identical=len(lot), extra_december_sales=len(full)-len(lot),
        lot_fee=D(new_ledger["fees"]), lot_adjustments=D(new_ledger["adverse_and_ticks"]),
        best=dict(symbol=best[0], entry=best[1], exit=old[best]["exit_time"],
                  original_net=old[best]["net"], lot_net=new[best]["net"],
                  lot_end_without_best=D(new_ledger["no_best"])))


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 -B with assertions enabled.")
    result = json.dumps(review(), indent=2, sort_keys=True, default=str) + "\n"
    receipt = HERE / "receipt.json"
    if sys.argv[1:] == ["--freeze"]:
        with receipt.open("x", encoding="utf-8") as dst:
            dst.write(result)
    assert receipt.read_text(encoding="utf-8") == result
    print("Matched dates, ledger amounts, common entries, best sale and prefix verified.")
