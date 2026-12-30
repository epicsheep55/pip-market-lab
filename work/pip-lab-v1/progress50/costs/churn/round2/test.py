import csv
import hashlib
import json
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
root = Path(__file__).resolve().parents[3]
rules = ("original", "robustness/omit_jump", "costs/impulse")
screen = json.loads((root / "Screen.json").read_text(encoding="utf-8"))
for file, field in (("Accounts.csv", "accounts"), ("Sales.csv", "trades")):
    with (root / file).open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == screen[field]


def rows(file):
    with (root / file).open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["rule"] in rules:
                yield (row["span"], int(row["micro"]), row["rule"]), row


accounts = {}
for key, row in rows("Accounts.csv"):
    assert key not in accounts and int(row["missing"]) == int(row["unresolved"]) == 0
    accounts[key] = row
assert len(accounts) == 24
ledger = {key: (0, D(0)) for key in accounts}
for key, row in rows("Sales.csv"):
    n, net = ledger[key]
    delta = D(row["credit"]) - D(row["debit"])
    assert delta == D(row["net"])
    ledger[key] = n + 1, net + delta
    assert 8 + net + delta == D(row["settled"])
for key, (n, net) in ledger.items():
    row = accounts[key]
    assert n == int(row["sales"]) > 0
    assert net == D(row["total_net"]) == D(row["cash"]) - 8
    assert net == D(row["gross"]) - D(row["cost"])

print("span fee candidate counts(c/o) original_net candidate_net o_at_c c_at_o count_delta gap count_share% no_asset_cash")
for span in ("all", "recent"):
    for fee in (0, 200, 310, 3100):
        m, original = ledger[span, fee, "original"]
        for candidate in rules[1:]:
            n, actual = ledger[span, fee, candidate]
            count_only, standardized = original * n / m, actual * m / n
            effect, gap = count_only - original, actual - original
            assert n < m and actual > count_only and standardized > original
            assert abs(effect + (actual - count_only) - gap) < D("1e-40")
            no_asset = D(accounts[span, fee, candidate]["no_asset"])
            print(span, fee, candidate.split("/")[1], f"{n}/{m}",
                  *(f"{x:+.6f}" for x in (original, actual, count_only, standardized, effect, gap)),
                  f"{100 * effect / gap:+.3f}%", f"{no_asset:.6f}")
print("16/16 comparisons, 24 account rows reconciled with", sum(n for n, net in ledger.values()), "sale rows")
