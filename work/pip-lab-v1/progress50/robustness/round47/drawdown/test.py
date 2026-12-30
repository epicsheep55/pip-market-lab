"""Run with Python 3.12 -B -I -S. Synthetic ledgers only."""
from decimal import Decimal as D
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def ledger(*events):
    rows, cash = [], D(8)
    for entry, sale, amount in events:
        cash += D(amount)
        rows.append(dict(entry=entry + ":00Z", exit=sale + ":00Z", debit=".50",
                         credit=str(D(".50") + D(amount)), net=amount, settled=str(cash)))
    return rows


def panel(full, restart):
    out = analyze({("daily", "full", "kucoin", "0"): full,
                   ("daily", "restart", "kucoin", "0"): restart})
    dumps(out, allow_nan=False)
    return out["daily|kucoin|0"]


full = ledger(("2025-08-01T01", "2025-08-02T01", ".04"),
              ("2025-11-30T01", "2025-12-01T00", ".12"),
              ("2025-12-04T01", "2025-12-05T01", "-.05"),
              ("2026-03-31T01", "2026-04-01T01", "-.04"),
              ("2026-04-02T01", "2026-04-03T01", ".08"),
              ("2026-07-31T01", "2026-08-01T00", ".08"),
              ("2026-10-09T01", "2026-10-10T01", "-.03"))
restart = ledger(("2026-08-01T01", "2026-08-02T01", ".02"))
p = panel(full, restart)
assert D(p["prior"]) == D(".15") and D(p["opening_settled"]) == D("8.15")
assert D(p["opening_debit"]) == D(".50") and D(p["opening_spendable"]) == D("7.65")
assert D(p["delta"]) == D(".03") and D(p["within_delta"]) == D("-.05")
assert D(p["end_delta"]) == D(".18")
assert [k for k, v in p["blocks"].items() if v["sign_change"]] == ["B", "D"]
assert [v["inherited_n"] for v in p["blocks"].values()] == [0, 1, 1, 1, 0]
assert all(v["within_n"] == 1 for v in p["blocks"].values())
only = panel(full[:-1], [])
assert only["blocks"]["D"]["sign_change"] and only["blocks"]["D"]["within_n"] == 0
assert not panel([], [])["blocks"]["D"]["sign_change"]
assert D(panel(restart, restart)["end_delta"]) == 0
rules = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
cases = {key: full if key[1] == "full" else restart
         for key in product(rules, ("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
panels = analyze(cases)
assert len(panels) == 36 and all(v == p for v in panels.values())
for bad in ([dict(full[0], settled="7")], [dict(full[0], net="-.04")],
            [dict(full[0], exit="2026-12-01T00:00Z")]):
    try:
        panel(bad, [])
    except ValueError:
        continue
    raise AssertionError("invalid recorded sale accepted")
print("36 synthetic panels, 4 boundary scenarios and 3 rejections passed")
