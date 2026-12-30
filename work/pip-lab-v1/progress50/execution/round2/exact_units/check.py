"""Check recorded spot lot sizes. Run Python 3.12 -B check.py."""
import csv
import hashlib
import itertools
import json
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
base = Path(__file__).resolve().parents[3]
manifest = json.loads((base / "Screen.json").read_bytes())


def fixed(path, digest):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest
    return data.decode("utf-8")


terms = "teams/quantity_hold/Rules.json"
freeze = json.loads(fixed(base / "Freeze.json", manifest["seal"]))
rules = json.loads(fixed(base.parent / terms, freeze["sources"][terms]))
keys = list(itertools.product(("costs/impulse", "robustness/omit_jump"), ("all", "recent"), ("0", "200")))
rows = {k: [] for k in keys}
expected = {}
for name, pin in [("Accounts", "accounts"), ("Sales", "trades")]:
    data = fixed(base / (name + ".csv"), manifest[pin])
    for r in csv.DictReader(data.splitlines()):
        k = r["rule"], r["span"], r["micro"]
        if k not in rows:
            continue
        if name == "Accounts":
            assert k not in expected and int(r["unresolved"]) == 0
            expected[k] = int(r["sales"])
            continue
        t = {field: D(x) for field, x in rules[r["symbol"]].items()}
        u, b, d = map(D, (r["units"], r["buy"], r["debit"]))
        p = u * b
        assert t["minimum"] <= u <= t["maximum"] and u % t["step"] == 0
        assert b > 0 and b % t["tick"] == 0
        assert max(t["quote_min"], t["min_funds"], D(".42")) <= p <= t["quote_max"]
        cap = min(D(".62"), (rows[k][-1][4] if rows[k] else D(8)) / 10)
        assert d == p * D("1.001") + D(k[2]) / 1000000
        assert d <= cap < d + b * t["step"] * D("1.001")
        rows[k].append((p, d, r["symbol"], u, D(r["settled"])))

for key, group in rows.items():
    assert len(group) == expected[key]
    p, d, syms, *_ = zip(*group)
    print(*key, len(group), min(p), max(p), min(d), max(d), p.count(D(".62")), syms.count("SOL"))
all_rows = sum(rows.values(), [])
sol = [(p, u) for p, _, sym, u, _ in all_rows if sym == "SOL"]
print("Rows", len(all_rows), "SOL rows", len(sol), "SOL principal", min(sol)[0], max(sol)[0],
      "SOL quantities", sorted({u for _, u in sol}))
