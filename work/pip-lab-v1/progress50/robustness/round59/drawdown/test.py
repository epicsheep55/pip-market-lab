"""Synthetic paths only. Python 3.12 -B -I -S."""
from decimal import Decimal as D
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(day, exit_day, debit, credit, symbol="XRP"):
    return dict(decision=day + "T00:00Z", entry=day + "T01:00Z", exit=exit_day + "T01:00Z",
                symbol=symbol, debit=debit, credit=credit, net=str(D(credit) - D(debit)),
                cap=".62", settled="original")


def run(rows, keep):
    case = ("daily", "kucoin", "0")
    path = dict(control=rows, skip=keep, blocked={"B": "SOL", "C": "", "D": ""})
    out = analyze({case: rows}, {case: path})["daily|kucoin|0"]
    dumps(out, allow_nan=False)
    return out


carry = sale("2025-11-30", "2025-12-01", ".60", ".65")
removed = sale("2026-03-31", "2026-04-01", ".59", ".52", "SOL")
final = sale("2026-08-01", "2026-08-01", ".62", ".53")
p = run([carry, removed, final], [carry, final])
assert D(p["skip"]["B"]["free_open"]) == D("7.4")
assert D(p["skip"]["B"]["free_close"]) == D("8.05")
assert D(p["skip"]["C"]["credits"]) == 0 and p["skip"]["C"]["min_cap_margin"] == ""
assert D(p["control"]["C"]["credits"]) == D(".52")
assert D(p["skip"]["D"]["min_free"]) == D("7.43")
assert D(p["skip"]["T"]["min_cap_margin"]) == 0
assert D(p["control"]["T"]["free_close"]) == D("7.89")
assert D(p["skip"]["T"]["free_close"]) == D("7.96")

losses = [sale(f"2025-10-{2*i+1:02}", f"2025-10-{2*i+2:02}", ".60", ".41") for i in range(10)]
fits = sale("2025-12-02", "2025-12-03", ".60", ".60")
changed = run(losses + [fits], losses + [fits])["control"]["B"]
assert changed["cap_changes"] == 1 and not changed["unsupported"]
assert D(changed["min_cap_margin"]) == D(".01")
fails = sale("2025-12-02", "2025-12-03", ".62", ".62")
halt = run(losses + [fails], losses + [fails])["control"]
assert all(x["unsupported"] == fails["decision"] and x["free_close"] is None for x in halt.values())
assert D(halt["B"]["min_cap_margin"]) == D("-.01")
assert run([], [])["skip"]["T"]["free_close"] == "8"
for changed in ([], [dict(carry, debit=".51")]):
    try:
        run([carry], changed)
    except ValueError:
        continue
    raise AssertionError("unauthorized schedule change")
print("4 synthetic account pairs and 2 rejection cases passed")
