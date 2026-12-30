"""Reconcile the exported tables using only their rows, hashes and the sealed calendar."""
import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS = "BNB BTC ETH SOL TAO XRP ZEC".split()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def table(name):
    with (HERE / (name + ".csv")).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def key(r):
    return r["rule"], r["span"], int(r["micro"])


def check():
    if not __debug__:
        raise RuntimeError("checks require assertions")
    for name in ("Original", "Accounts"):
        receipt = json.loads((HERE / (name + "Checks.json")).read_text(encoding="utf-8"))
        assert receipt["accounts_sha256"] == digest(HERE / (name + ".csv"))
        assert receipt["months_sha256"] == digest(HERE / (name + "Monthly.csv"))
        assert receipt["calculator_sha256"] == digest(HERE / "calculate.py")
    assert receipt["nominations_sha256"] == digest(HERE.parents[1] / "Nominations.csv")
    accounts = table("Accounts")
    months = table("AccountsMonthly")
    assert [r for r in accounts if r["rule"] == "original"] == table("Original")
    assert [r for r in months if r["rule"] == "original"] == table("OriginalMonthly")
    ledger = defaultdict(list)
    for m in months:
        ledger[key(m)].append(m)
    names = {r["rule"] for r in accounts}
    screen = {n: True for n in names}
    expected = {(n, span, charge) for n in names for span in ("all", "recent")
                for charge in (0, 200, 310, 3100)}
    assert len(names) == 25 and len(accounts) == 200 and len(months) == 2200
    assert expected == set(ledger) == {key(r) for r in accounts}
    open_months = missing = unresolved = losses = 0
    for r in accounts:
        name, span, charge = k = key(r)
        days = 514 if span == "all" else 149
        assert len(ledger[k]) == (17 if span == "all" else 5)
        assert len(ledger[k]) == len({m["month"] for m in ledger[k]})
        assert sum(int(m["days"]) for m in ledger[k]) == days
        cash = closed = D(8)
        for m in ledger[k]:
            cash += D(m["received"]) - D(m["paid"])
            closed += D(m["closed_net"])
            assert cash == D(m["cash"]) and closed == D(m["start_plus_closed_net"])
            assert D(m["open_debit"]) == closed - cash
            open_months += closed > cash
        assert cash == closed == D(r["cash"])
        visits = [int(r[s + "_sales"]) for s in SYMBOLS]
        net = [D(r[s + "_net"]) for s in SYMBOLS]
        assert sum(visits) == int(r["sales"]) == sum(int(m["sales"]) for m in ledger[k])
        assert sum(max(0, i - 1) for i in visits) == int(r["repeats"])
        assert cash == D(8) + sum(net)
        assert D(r["no_asset"]) == cash - max([D(0)] + net)
        assert D(r["no_best"]) == cash - D(r["best_sale"])
        missing += int(r["missing_entry"])
        unresolved += int(r["unresolved"])
        if charge in (0, 200):
            eligible = not int(r["unresolved"]) and cash > max(D(8), D(r["passive"]))
            if span == "all":
                losses += D(r["no_asset"]) < 8
                eligible &= sum(visits) >= 100 and min(D(r["no_best"]), D(r["no_asset"])) > 8
            screen[name] &= eligible
    assert all(screen[r["rule"]] == bool(int(r["rule_pass"])) for r in accounts)
    result = dict(verified_accounts=len(accounts), reconciled_months=len(months),
                  months_ending_with_purchase=open_months, missing_entries=missing,
                  unresolved_sales=unresolved, full_cases_below_8_without_top_asset_at_required_charges=losses,
                  rules_passing=sum(screen.values()), accounts_sha256=receipt["accounts_sha256"],
                  checks_sha256=digest(HERE / "checks.py"), audit_sha256=digest(Path(__file__)))
    (HERE / "Audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    check()
