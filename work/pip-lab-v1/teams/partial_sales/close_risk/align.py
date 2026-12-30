"""Compare six exact-sizing controls with the partial_sales lead's base ledgers."""
import csv
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

assert __debug__ and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
HERE = Path(__file__).resolve().parent
LEAD = HERE.parent


def rows(path, own, monthly):
    ledger = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if own and r["method"] != "exact":
                continue
            if not own and (r["start"], r["cost"], r["scenario"], r["policy"]) != (
                    "2017-01", "standard", "base", "partial"):
                continue
            if r["fund"] not in ("SPY", "QQQ"):
                continue
            income = D(r["monthly_income" if own else "contribution"])
            key = r["fund"], income, r["month"] if monthly else None
            assert key not in ledger
            ledger[key] = r
    return ledger


def compare():
    counts = Counter()
    errors = Counter()
    for own_file, other_file, monthly in (("Monthly.csv", "Months.csv", True),
                                           ("Accounts.csv", "Accounts.csv", False)):
        ours = rows(HERE / own_file, True, monthly)
        theirs = rows(LEAD / other_file, False, monthly)
        assert set(ours) == set(theirs) and len(ours) == (684 if monthly else 6)
        for key, r in ours.items():
            a = theirs[key]
            if monthly:
                dates = {
                    "start_day": r["first_session"], "end_day": r["last_session"], "buy_date": r["buy_date"],
                    "release_day": r["release_check_date"] if D(r["released"]) else "",
                    "sale_date": r["last_session"] if D(r["sold_units"]) else "",
                }
                numeric = {
                    "opening": r["open_value"], "closing": r["end_value"], "deposit": r["deposit"],
                    "supplied": r["supplied"], "external_spent": r["outside_spent"], "gain": r["gain"],
                    "allocated": r["allocated"], "released": r["released"], "paid": r["household_funded"],
                    "gap_available": r["gap"], "cash_close": r["end_idle"], "exit_reserve": r["estimated_exit_fee"],
                    "pending": r["allocated"], "buys": int(D(r["buy_budget"]) > 0),
                    "sales": int(D(r["sold_units"]) > 0), "fees": D(r["buy_fee"]) + D(r["sale_fee"]),
                    "sale_gross": D(r["sale_fee"]) + D(r["sale_proceeds"]),
                    "buy_gross": D(r["buy_budget"]) - D(r["buy_fee"]),
                }
                tolerance = D(".00001")
            else:
                dates = {}
                numeric = {
                    "supplied": r["principal"], "start_spending_cash": r["at_switch"], "buys": r["buy_count"],
                    "sales": r["sale_count"], "fees": r["total_fees"], "final_cash": r["free_final_cash"],
                    "gain": r["lifetime_gain"], "average_gain": r["investment_gain_per_month"],
                    "spending_phase_gain": r["spending_gain"], "external_spent": r["outside_spent"],
                    "allocated": r["allocated"], "released": r["released"], "pending": r["pending"],
                    "paid": r["household_funded"], "full_available": r["full_of_54"],
                    "available_shortfall": r["all_gap"],
                }
                tolerance = D(".00500001")
            for field, expected in numeric.items():
                difference = abs(D(expected) - D(a[field]))
                assert difference <= tolerance, (key, field, expected, a[field])
                counts[own_file] += 1
                errors[own_file] = max(errors[own_file], difference)
            for field, expected in dates.items():
                assert a[field] == expected, (key, field, expected, a[field])
                counts[own_file] += 1
    return {
        "matched_controls": 6, "matched_monthly_rows": 684,
        "matched_fields": dict(counts), "total": sum(counts.values()),
        "largest_numeric_difference": {k: str(v) for k, v in errors.items()},
        "monthly_tolerance": "0.00001", "account_display_tolerance": "0.00500001",
        "hashes": {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in (
            "align.py", "Accounts.csv", "Monthly.csv", "../Accounts.csv", "../Months.csv")},
    }


if __name__ == "__main__":
    receipt = json.dumps(compare(), sort_keys=True, indent=2) + "\n"
    path = HERE / "Align.json"
    if path.exists():
        assert path.read_bytes() == receipt.encode()
    else:
        with path.open("xb") as fh:
            fh.write(receipt.encode())
    print(receipt)
