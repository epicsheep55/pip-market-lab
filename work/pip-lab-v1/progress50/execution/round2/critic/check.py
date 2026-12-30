"""Read archived sales only. Each span and fee remains a separate comparison."""
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

root = Path(__file__).resolve().parents[3]
teams = root.parent / "teams"
study = teams / "spot_fit_213"
def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

q = read(study / "kucoin_quotes.json")
ref = datetime.fromtimestamp(q["time"] / 1000, timezone.utc)
with (study / "Sizing.csv").open() as f:
    fits = {r["base"]: Decimal(r["qty"]) for r in csv.DictReader(f)
            if r["venue"] == "kucoin" and r["cents"] == "62"
            and r["quantity_both_sides_and_stress"] == "True"}
shared = set("BNB ETH SOL XRP ZEC".split())
om, imp = "robustness/omit_jump", "costs/impulse"
expected = {(om,"all"): (133,56), (om,"recent"): (25,2),
            (imp,"all"): (155,69), (imp,"recent"): (27,4)}
cases = {(name, span, fee): Counter() for name, span in expected for fee in ("0","200")}
same_size, last = set(), ""
with (root / "Sales.csv").open() as f:
    for r in csv.DictReader(f):
        k = r["rule"], r["span"], r["micro"]
        if k not in cases:
            continue
        s = r["symbol"]
        cases[k][s] += 1
        last = max(last, r["exit"])
        if fits.get(s) == Decimal(r["units"]):
            same_size.add((s, r["entry"], r["exit"]))
for (name, span, fee), c in cases.items():
    assert set(c) == (shared if name == om else shared | {"BTC"})
    assert (sum(c.values()), c["ZEC"]) == expected[name,span]
    print(name, span, fee, dict(sorted(c.items())))
assert set(fits) == shared - {"ZEC"} | {"BTC"} and fits["SOL"] == Decimal(".010")
assert {i["symbol"] for i in q["items"]} == {s+"-USDT" for s in shared | {"BTC","TAO"}}
assert len(same_size) == 3 and {s for s,_,_ in same_size} == {"SOL"}
assert datetime.fromisoformat(last) < ref
collision = read(teams / "asset_identity/Audit.json")["join_diagnostic"]
assert (collision["same_label"], collision["same_label_different_mint"]) == (30,10)
ids = read(teams / "route_identity/Interfaces.json")["same_named_discriminators_equal_across_programs"]
assert len(ids) == 2 and all(ids.values())
print("8/8 scenario rosters checked. Last exit", last, "snapshot", ref)
print("Shared size only", sorted(same_size))
