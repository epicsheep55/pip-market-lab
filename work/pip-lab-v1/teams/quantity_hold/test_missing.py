"""Exercise a totally absent feed without touching any venue files."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

from record import TICKERS, check, require_version
from score import calculate
from guide import draw
from diagnostic import split
import json

if __name__ == "__main__":
    require_version()
    bars = {s:{} for s in TICKERS}
    audit = {s:dict(valid=0,turnover_price_warnings=[]) for s in TICKERS}
    files = calculate(bars,audit)
    summary = json.loads(files["Accounts.json"])
    check(all(r["cash"] == "8" and r["reviews"] == r["missed_history"]
              for k,r in summary.items() if k.endswith("/lot")), "Idle balance")
    check(all(r["cash"] is None and r["unresolved"] is not None
              for k,r in summary.items() if k.endswith("/sol")), "Blocked benchmark")
    check(all(not row["complete_data"] for key,row in json.loads(files["Checks.json"])["cases"].items()),
          "Failed coverage")
    check(split(summary["all/10/lot"],summary["all/10/frac"],{})["final_difference"] == 0,
          "Empty arithmetic")
    check(draw(summary) is None,"No chart for missing prices")
    print("Absent feed withholds all scans, benchmark, positive classification and chart.")
