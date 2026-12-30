"""Verify the independent calculator's booked sales. No candidate selection or price replay."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path

if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
    raise SystemExit("Use Python 3.12 -B with assertions enabled")
getcontext().prec = 55
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MACHINE = HERE / "calculator"
LEGACY = HERE.parent / "calculator"
PLAN = ROOT / "affordable/Plan.md"
LOTS = ROOT.parent / "teams/quantity_hold/Rules.json"
FROZEN = {
    PLAN: "fd808770dce601cddbcb61debe526c2d94e2daae5e45455856d061758d93cb2a",
    LOTS: "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    LEGACY / "Accounts.csv": "2437ef57908e45af0db6ff570503c0196d174f3b24122a7ffd9f243eddd1a934",
    LEGACY / "transfer/Accounts.csv": "795da712fc9d480432eb69793b22c4ab937593ce3d90c6647dad5afeb213fb22",
}
TIMES = {"early": ("2024-07-08", "2025-07-25"), "later": ("2025-08-01", "2026-12-28"),
         "recent": ("2026-08-01", "2026-12-28")}
FEES = ("0", "200", "310", "3100")
METHODS = ("usual", "size", "rotate", "both")
KEYS = tuple(product(TIMES, METHODS, FEES))
KEY_FIELDS = "period strategy micro".split()
SUMMARY = KEY_FIELDS + "sales cash no_best no_asset drawdown positive stops passive usual missing unresolved".split()
LEDGER = KEY_FIELDS + "decision symbol entry exit reason units buy sell debit credit net settled".split()
HOUR = timedelta(hours=1)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def records(path, header=None):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if header:
            assert reader.fieldnames[:len(header)] == header, reader.fieldnames
            assert len(set(reader.fieldnames)) == len(reader.fieldnames)
        for row in reader:
            assert None not in row and None not in row.values()
            yield row


def baseline():
    controls = {}
    for name in ("Accounts.csv", "transfer/Accounts.csv"):
        for row in records(LEGACY / name):
            if row["rule"] != "robustness/omit_jump":
                continue
            span = row.get("period", row.get("span"))
            if span not in ("early", "all", "recent"):
                continue
            k = ("later" if span == "all" else span, row["micro"])
            assert k not in controls
            controls[k] = row
    assert set(controls) == set(product(TIMES, FEES))
    return controls


def stamp(value):
    t = datetime.fromisoformat(value)
    assert value == t.strftime("%Y-%m-%dT%H:00Z") and t.minute == 0
    return t


def check_path(key, report, history, rules, old):
    period, strategy, fee = key
    begin, end = (stamp(day + "T00:00Z") for day in TIMES[period])
    assert D(report["passive"]) == D(old["passive"]) and D(report["usual"]) == D(old["cash"])
    assert report["missing"] == report["unresolved"] == "0"
    assert len(history) == int(report["sales"])
    if strategy == "usual":
        for column in "sales cash no_best no_asset drawdown positive stops passive".split():
            assert D(report[column]) == D(old[column]), (key, column)
    last, banned = begin - HOUR, ""
    balances = [D(8)]
    fixed = D(fee) / 1_000_000
    pnl, by_coin = [], Counter()
    for row in history:
        decision, bought, sold = (stamp(row[k]) for k in ("decision", "entry", "exit"))
        assert last < decision and (decision - begin) % (6 * HOUR) == timedelta()
        assert begin <= decision and bought == decision + HOUR and bought + 24 * HOUR < end
        assert bought <= sold <= bought + 24 * HOUR
        assert row["reason"] == ("time" if sold == bought + 24 * HOUR else "stop")
        symbol = row["symbol"]
        if strategy in ("rotate", "both"):
            assert symbol != banned
        rule = rules[symbol]
        units, buy, sell, debit, credit, net, settled = (D(row[k]) for k in LEDGER[8:])
        assert units > 0 and buy > 0 and sell > 0
        tick = rule["tick"]
        step = rule["step"]
        assert buy % tick == 0 and sell % tick == 0
        assert rule["minimum"] <= units <= rule["maximum"] and units % step == 0
        stress = (buy * D(".85") * D(".999") // tick) * tick
        if row["reason"] == "stop":
            assert sell <= stress
        for price in (buy, sell, stress):
            assert max(rule["min_funds"], rule["quote_min"]) <= units * price <= rule["quote_max"]
        cap = min(D(".62"), balances[-1] / 10)
        assert units * buy >= D(".42")
        assert debit <= cap < debit + step * buy * D("1.001")
        assert debit - fixed == units * buy * D("1.001")
        assert credit + fixed == units * sell * D(".999")
        assert net == credit - debit and settled == balances[-1] + net
        balances.append(settled)
        pnl.append(net)
        by_coin[symbol] += net
        last, banned = sold, symbol
    assert balances[-1] == D(report["cash"]) == 8 + sum(by_coin.values())
    assert D(report["no_best"]) == balances[-1] - max([D(0), *pnl])
    assert D(report["no_asset"]) == balances[-1] - max([D(0), *by_coin.values()])
    assert int(report["positive"]) == sum(n > 0 for n in pnl)
    assert int(report["stops"]) == sum(t["reason"] == "stop" for t in history)
    # Check the worst future decline from each settlement, including starting cash.
    assert D(report["drawdown"]) == max(x - min(balances[i:]) for i, x in enumerate(balances))
    assert max(balances) == D(report["peak"])
    principal = sum(D(t["units"]) * D(t["buy"]) for t in history)
    value = sum(D(t["units"]) * D(t["sell"]) for t in history)
    assert principal == D(report["principal"])
    assert sum(D(t["credit"]) for t in history) == D(report["received"])
    assert sum(D(t["debit"]) for t in history) == D(report["paid"])
    assert 2 * fixed * len(history) == D(report["fixed"])
    assert (principal + value) / 1000 == D(report["commission"])
    assert D(report["fees"]) == D(report["fixed"]) + D(report["commission"])
    assert D(report["adverse_ticks"]) >= 0
    assert D(report["expenses"]) == D(report["fees"]) + D(report["adverse_ticks"])
    assert D(report["cash"]) == 8 + value - principal - D(report["fees"])
    assert D(report["best_sale"]) == max([D(0), *pnl])
    top = max(sorted(k for k, v in by_coin.items() if v > 0), key=by_coin.get, default="")
    assert top == report["best_asset"] and by_coin[top] == D(report["asset_net"])
    assert all(D(report[s + "_net"]) == by_coin[s] for s in rules)
    count = Counter(r["symbol"] for r in history)
    assert all(int(report[s + "_sales"]) == count[s] for s in rules)
    assert int(report["up_sales"]) + int(report["down_sales"]) == len(history)
    assert int(report["repeat_sales"]) == sum(a["symbol"] == b["symbol"] for a,b in zip(history, history[1:]))
    assert int(report["alternate_sales"]) <= int(report["rerouted"]) <= int(report["selected"])
    assert int(report["reviews"]) == (end - begin) // (6 * HOUR)
    assert int(report["reviews"]) == sum(int(report[k]) for k in
        "busy late no_rank exhausted weekly_fail close_fail open_fail missing unresolved sales".split())
    if strategy in ("usual", "rotate"):
        assert int(report["size_skip"]) == 0
    else:
        assert int(report["close_fail"]) == 0
    if strategy in ("usual", "size"):
        assert int(report["rotate_skip"]) == 0
    if strategy == "usual":
        assert int(report["rerouted"]) == 0


def challenge(accounts, sales, old, rules):
    """Alter isolated copies of ledger fields only. No new transactions or choices."""
    key = "later", "both", "200"
    report, rows = accounts[key], sales[key]
    edits = [
        (None, "missing", "1"), (None, "unresolved", "1"), (None, "cash", "8"),
        (None, "drawdown", "-1"), (None, "no_asset", "-1"),
        (0, "entry", rows[0]["decision"]), (0, "credit", ""),
        (0, "units", "0"), (1, "symbol", rows[0]["symbol"]), (1, "decision", rows[0]["exit"]),
    ]
    for idx, field, value in edits:
        a, b = dict(report), list(rows)
        if idx is None:
            a[field] = value
        else:
            b[idx] = {**b[idx], field: value}
        try:
            check_path(key, a, b, rules, old[key[0], key[2]])
        except (AssertionError, ArithmeticError):
            continue
        raise AssertionError("Unchecked field " + field)
    return len(edits)


def main():
    for file, fingerprint in FROZEN.items():
        assert digest(file) == fingerprint, file.name
    signed = json.loads((MACHINE / "Receipt.json").read_bytes())
    assert signed["controls"] == 12 and signed["accounts"] == 48
    assert signed["replay_sha256"] == digest(MACHINE / "replay.py")
    for name in ("Sales.csv", "Accounts.csv", "Skipped.csv"):
        ref = signed["outputs"][name]
        assert (MACHINE / name).stat().st_size == ref["bytes"]
        assert digest(MACHINE / name) == ref["sha256"]
    old = baseline()
    rules = {s: {k: D(v) for k, v in r.items()} for s, r in json.loads(LOTS.read_bytes()).items()}
    accounts, sales = {}, {k: [] for k in KEYS}
    for row in records(MACHINE / "Accounts.csv", SUMMARY):
        key = tuple(row[k] for k in KEY_FIELDS)
        assert key not in accounts
        accounts[key] = row
    assert set(accounts) == set(KEYS)
    for row in records(MACHINE / "Sales.csv", LEDGER):
        key = tuple(row[k] for k in KEY_FIELDS)
        sales[key].append(row)
    for key in KEYS:
        check_path(key, accounts[key], sales[key], rules, old[key[0], key[2]])
        base = (key[0], "usual", key[2])
        record = accounts[key]
        previous = {(t["entry"], t["symbol"]) for t in sales[base]}
        actual = {(t["entry"], t["symbol"]) for t in sales[key]}
        assert len(actual & previous) == int(record["same_entry"])
        assert len(actual - previous) == int(record["new_entries"])
        assert len(previous - actual) == int(record["foregone"])
        assert D(record["delta_cash"]) == D(record["cash"]) - D(accounts[base]["cash"])
        assert D(record["delta_cash"]) == D(record["new_net"]) - D(record["foregone_net"]) + D(record["matched_delta"])
        assert D(record["delta_expenses"]) == D(record["expenses"]) - D(accounts[base]["expenses"])
        # Verify each printed reason against the corresponding booked amount.
        failed = set()
        if D(record["cash"]) <= 8:
            failed.add("cash")
        if D(record["cash"]) <= D(record["passive"]):
            failed.add("passive")
        if key[0] != "recent":
            if len(actual) < 100:
                failed.add("sales")
            failed.update(k for k in ("no_best", "no_asset") if D(record[k]) <= 8)
            if key[1] != "usual" and D(record["cash"]) <= D(record["usual"]):
                failed.add("usual")
        assert set(record["failed_checks"].split("|")) - {""} == failed
        assert int(record["required"]) == int(key[2] in ("0", "200"))
    for name in METHODS[1:]:
        cases = [r for k, r in accounts.items() if k[1] == name]
        required = [r for r in cases if r["required"] == "1"]
        assert len(required) == 6 and len(cases) == 12
        verdict = not any(r["failed_checks"] for r in required)
        assert all(int(r["strategy_pass"]) == verdict for r in cases)
        assert signed["passes"][name] == verdict
    assert signed["sales"] == sum(map(len, sales.values()))
    paths = [HERE / "Scope.md", Path(__file__).resolve(), MACHINE / "Accounts.csv", MACHINE / "Sales.csv",
             MACHINE / "Skipped.csv", MACHINE / "replay.py", MACHINE / "Receipt.json"]
    receipt = {
        "controls": len(old), "accounts": len(accounts), "sale_rows": sum(len(v) for v in sales.values()),
        "rows_by_period": {p: sum(len(v) for k, v in sales.items() if k[0] == p) for p in TIMES},
        "rotation_sales": sum(len(v) for k, v in sales.items() if k[1] in ("both", "rotate")),
        "negative_checks": challenge(accounts, sales, old, rules),
        "unresolved": 0, "missing_entries": 0,
        "files": {p.relative_to(HERE).as_posix(): digest(p) for p in paths},
        "plan_sha256": digest(PLAN),
    }
    target = HERE / "Receipt.json"
    if sys.argv[1:] == ["--save"]:
        with target.open("x", encoding="utf-8", newline="") as f:
            json.dump(receipt, f, indent=2)
            f.write("\n")
    if sys.argv[1:] != ["--preview"]:
        assert json.loads(target.read_bytes()) == receipt
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
