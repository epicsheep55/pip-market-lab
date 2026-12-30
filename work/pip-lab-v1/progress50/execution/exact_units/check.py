"""Check fixed receipts only. From this folder run Python 3.12 -B check.py."""
import csv
import hashlib
import json
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
root = Path(__file__).resolve().parents[3]
hold = root / "teams/quantity_hold"
resale = root / "runs/brief29/resale"


def read(path, pins):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == pins[path.name]
    return data.decode("utf-8").splitlines()


pins = json.loads((hold / "Receipt.json").read_bytes())["outputs"]
accounts = csv.DictReader(read(hold / "Accounts.csv", pins))
account, = [a for a in accounts if (a["window"], a["adverse_bp"], a["kind"]) == ("all", "10", "lot")]
cash, n = D(8), 0
for r in csv.DictReader(read(hold / "Sales.csv", pins)):
    if r["case"] != "all/10/lot":
        continue
    units = D(r["units"])
    debit = units * D(r["buy"]) * D("1.001")
    credit = units * D(r["sale"]) * D("0.999")
    assert units > 0 and debit == D(r["debit"]) and credit == D(r["credit"])
    assert credit - debit == D(r["net"])
    cash += credit - debit
    assert cash == D(r["settled"])
    n += 1
assert n == int(account["sales"]) == 266 and cash == D(account["cash"])
print(n, "simulated sales reconciled, ending cash", cash)

agreement = json.loads((resale / "Agreement.json").read_bytes())
assert agreement["match"]
coverage = json.loads("".join(read(resale / "Coverage.json", agreement["sources"])))
within = coverage["counts"]["within"]
assert within["count"] == 7
assert within["periods"] == {"15-30": {"absent": 1, "larger": 1, "later_quote": 5},
                             "45-55": {"absent": 2, "later_quote": 5}}
assert all(sum(p.values()) == 7 for p in within["periods"].values())
print("No exact or smaller usable quote in either window for the same seven reviews.")


def conditional_net(sale_units, minimum):
    # Synthetic 100-unit lot. Amounts in millionths of a dollar at parity.
    return minimum - 750000 - 2 * 3100 if sale_units == 100 else None


assert conditional_net(101, 760000) is None
assert conditional_net(100, 755000) == -1200
assert 760000 - 750000 - 2 * 3100 == 3800  # indication only
print("Synthetic exact lot: indicated +3800 vs conditional minimum -1200 millionths.")
