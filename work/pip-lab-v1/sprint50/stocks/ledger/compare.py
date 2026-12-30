"""Read-only comparison of the original-logic replay and decimal ledger."""
from decimal import Decimal as D
from pathlib import Path
import json
import sys

if sys.version_info[:2] != (3, 12) or not (sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Python 3.12 -B -I -S required")

here = Path(__file__).resolve().parent
ledger = json.loads((here / "Ledger.json").read_bytes())["scenarios"]
replay = json.loads((here.parent / "Replay.json").read_bytes(), parse_float=D)["paths"]
common = ("fees", "turnover", "buys", "sales", "closures", "net")
diffs, dates = [], 0
for bp, paths in ledger.items():
    for key, path in paths.items():
        other = replay[bp][key.replace("_gap", "_skip")]
        diffs.extend(abs(D(path[k]) - other[k]) for k in common + ("final",))
        for a, b in zip(path["months"], other["months"], strict=True):
            if (a["month"], a["purchase_session"]) != (b["month"], b["purchase_session"]):
                raise ValueError("mismatched month or purchase date")
            dates += 1
            diffs.extend(abs(D(a[k]) - b[k]) for k in common + ("closing", "drawdown"))
if len(diffs) != 390 or dates != 40 or max(diffs) > D("1e-7"):
    raise ValueError("replay discrepancy")
print(len(diffs), "numeric comparisons and", dates, "month/date pairs matched. Largest error", max(diffs))
