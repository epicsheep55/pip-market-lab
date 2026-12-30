"""PIP-457. Read the signed eight cases and check the single display without writes."""
from decimal import Decimal as D
from pathlib import Path
from hashlib import sha256
import json
import sys

BASE = Path(__file__).resolve().parent
ARCHIVE = BASE.parents[1] / "relay128"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def data(path):
    need(path.is_file() and 0 < path.stat().st_size < 60000, path.name)
    return path.read_bytes()


def label(delta):
    return f"+${delta:.4f}" if delta > 0 else f"**−${-delta:.4f}**"


need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
owners = json.loads(data(BASE / "Owners.json"))
need([(r["id"],r["file"]) for r in owners] == [
    ("visual","Review.md"),("precision","precision/Precision.json"),("critic","critic/Challenge.md")], "Proof paths")
need(len({r["task"] for r in owners}) == 3, "Repeated role")
report = data(BASE / "Review.md").decode()
precision = json.loads(data(BASE / "precision/Precision.json"))
critic = data(BASE / "critic/Challenge.md").decode()
source = data(ARCHIVE / "ideas/Result.json")
inventory = json.loads(data(ARCHIVE / "operator/Inventory.json"))
stamp, = [r["hashes"]["Result.json"] for r in inventory["teams"] if r["id"] == 440 and r["lead"]=="ideas"]
need(sha256(source).hexdigest() == stamp == precision["sha256"] ==
     "9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974","Source changed")
result = json.loads(source)
need(result["id"] == "PIP-440" and result["decision"] == "reject" and not result["accepted_for_live_use"],"Outcome")
need(result["missing"] == result["unresolved"] == result["new_market_evidence"] == precision["fresh_sales"] == 0, "Coverage")
need(result["original_days"]==487 and result["restart_days"]==122 and result["evidence_is_overlapping"], "Dates")
cases = result["case_results"]
keys = ["/".join(row[k] for k in ("window","feed","micro")) for row in cases]
need(len(set(keys))==len(keys)==8 and keys == precision["window_feed_micro"], "Cases")
rows = [line for line in report.splitlines() if line.startswith("|")]
need(len(rows)==10 and rows[0]=="| History and feed | Costs | End cash | vs. $8 | vs. daily |", "Display headers")
both = cash_wins = hidden = 0
for i, case in enumerate(cases):
    cash, daily = D(case["cash"]), D(case["daily"])
    a, b = cash - 8, cash - daily
    need(a == D(precision["switch_minus_8"][i]) and b == D(precision["switch_minus_daily"][i]),keys[i])
    need((a <= 0) == ("above_cash" in case["failures"]) and (b <= 0) == ("above_daily" in case["failures"]), keys[i])
    need((a > 0 and b > 0) == (case["feed"]=="kucoin"), "Joint threshold")
    run = {"full":"Long","restart":"Restart"}[case["window"]]
    venue = {"kucoin":"KuCoin","binance":"Binance"}[case["feed"]]
    fee = {"0":"Base","200":"Extra"}[case["micro"]]
    need(rows[i+2]==f"| {run} {venue} | {fee} | ${cash:.4f} | {label(a)} | {label(b)} |",keys[i])
    for gap in (a,b):
        if gap < 0:
            exact = f"${-gap:.12f}"
            need(exact in report and exact in critic, "Exact gap "+keys[i])
    cash_wins += a>0
    both += min(a,b)>0
    hidden += a<0 and round(cash,2)==8
need((cash_wins,both,hidden)==(6,4,1), "Rounding or comparison changed")
need(all(s in report for s in ("Six of eight","four KuCoin","$8.00","A tie also fails","No fresh paper sales")), "Caveats")
print("PIP-457 verified. 8 balances, 16 signed gaps, 4 exact shortfalls, 1 hidden loss and zero fresh sales.")
