"""Reconcile archived lot sales by UTC exit day. No prices fetched or trades replayed."""
import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "quantity_hold"
FILES = [DATA / "Sales.csv", DATA / "Accounts.csv"]
CASES = ["all/" + bp + "/lot" for bp in ("0", "10", "40")]
TERMS = ("debit", "credit", "principal", "fees", "gross", "adverse_and_ticks", "net")
START = D("8")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as src:
        yield from csv.DictReader(src)


def signs(values):
    return dict(positive=sum(v > 0 for v in values), negative=sum(v < 0 for v in values),
                flat=sum(v == 0 for v in values))


def digest(rows, ledger):
    bp = D(ledger["adverse_bp"]) / 10000
    days, daily_sales = defaultdict(D), defaultdict(int)
    cash = START
    for row in rows:
        assert row["exit_utc"].endswith("Z")
        day = datetime.fromisoformat(row["exit_utc"]).date()
        assert date(2025, 8, 1) <= day <= date(2026, 12, 27)
        base, exit_base = D(row["raw_open"]), D(row["raw_exit"])
        bought, sold, qty = D(row["buy"]), D(row["sale"]), D(row["units"])
        assert bought >= base * (1 + bp) and sold <= exit_base * (1 - bp)
        debit, credit = D(row["debit"]), D(row["credit"])
        assert debit == bought * qty * D("1.001") and credit == sold * qty * D(".999")
        assert D(row["fees"]) == (bought + sold) * qty / 1000
        gross, friction = (exit_base - base) * qty, ((bought - base) + (exit_base - sold)) * qty
        assert gross == D(row["gross"]) and friction == D(row["adverse_and_ticks"])
        net = credit - debit
        assert net == D(row["net"]) == gross - friction - D(row["fees"])
        cash += net
        assert cash == D(row["settled"])
        days[day.isoformat()] += net
        daily_sales[day.isoformat()] += 1
    totals = {k: sum(D(row[k]) for row in rows) for k in TERMS}
    assert all(v == D(ledger[k]) for k, v in totals.items())
    assert cash == D(ledger["cash"]) and totals["net"] == D(ledger["closed_net"])
    assert len(rows) == int(ledger["sales"])
    assert sum(D(r["net"]) > 0 for r in rows) == int(ledger["wins"])
    best = max(rows, key=lambda r: D(r["net"]))
    without = cash - D(best["net"])
    assert without == D(ledger["no_best"])
    balances, monthly, yearly = {}, defaultdict(D), defaultdict(D)
    balance = START
    for day, n in sorted(days.items()):
        balance += n
        balances[day] = balance
        monthly[day[:7]] += n
        yearly[day[:4]] += n
    assert balance == cash
    first_gain = next(d for d in balances if days[d] > 0)
    first_ahead = next(d for d in balances if balances[d] > START)
    month_details = {}
    for m, n in monthly.items():
        selected = [day for day in days if day.startswith(m)]
        month_details[m] = dict(net=n, closing_cash=balances[max(selected)],
                                sales=sum(daily_sales[d] for d in selected), days=len(selected),
                                **signs([days[d] for d in selected]))
    def snapshot(day):
        return dict(day=day, net=days[day], closing_cash=balances[day])
    return dict(sales=len(rows), sales_signs=signs([D(r["net"]) for r in rows]),
                exit_days=len(days), day_signs=signs(days.values()), cash=cash,
                multiple_sales_dates={d: n for d, n in daily_sales.items() if n > 1},
                first=snapshot(min(days)), first_gain=snapshot(first_gain),
                first_cumulative_gain=snapshot(first_ahead), last=snapshot(max(days)),
                best=dict(symbol=best["symbol"], exit_utc=best["exit_utc"], net=D(best["net"]),
                          cash_omitting_only_this_net=without, net_omitting_only_this_net=without-START),
                amounts=totals, years=dict(yearly),
                net_to_nov_30_2026=sum(n for d, n in days.items() if d < "2026-12-01"),
                net_dec_1_27_2026=monthly["2026-12"], months=month_details,
                complete_months=signs([n for m, n in monthly.items() if m < "2026-12"]),
                months_with_partial_december=signs(monthly.values()))


def matches(x, y):
    pairs = list(zip(x, y, strict=True))
    shared = ("symbol", "decision_utc", "entry_utc", "exit_utc", "reason")
    return dict(n=len(pairs), same_exit_timestamp=sum(a["exit_utc"] == b["exit_utc"] for a, b in pairs),
                same_symbol_times_and_reason=sum(all(a[k] == b[k] for k in shared) for a, b in pairs),
                different_units=sum(D(a["units"]) != D(b["units"]) for a, b in pairs),
                different_raw_exits=sum(a["raw_exit"] != b["raw_exit"] for a, b in pairs),
                different_raw_exits_at_stops=sum(a["raw_exit"] != b["raw_exit"] and a["reason"] == b["reason"] == "stop"
                                                  for a, b in pairs))


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 -B, assertions on.")
    sales = {key: [] for key in CASES}
    for row in read(FILES[0]):
        if row["case"] in sales:
            sales[row["case"]].append(row)
    for rows in sales.values():
        rows.sort(key=lambda r: r["exit_utc"])
    ledgers = {"/".join(r[k] for k in ("window", "adverse_bp", "kind")): r for r in read(FILES[1])}
    receipt = dict(sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in FILES},
                   cases={k: digest(rows, ledgers[k]) for k, rows in sales.items()},
                   matched_by_exit_order_10_vs_40=matches(sales[CASES[1]], sales[CASES[2]]),
                   matched_by_exit_order_10_vs_0=matches(sales[CASES[1]], sales[CASES[0]]),
                   fee_rate_each_side="0.001", currency="USD", group_by="UTC sale date")
    path = HERE / "receipt.json"
    output = json.dumps(receipt, sort_keys=True, indent=2, default=str) + "\n"
    if sys.argv[1:] == ["--freeze"]:
        with path.open("x", encoding="utf-8") as dst:
            dst.write(output)
    assert path.read_text(encoding="utf-8") == output
    print("All three lot ledgers, balances, sale dates and the aggregate receipt reconcile.")
