"""Offline scope and identifier check only. No new price, hypothetical sale or score."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import runpy
import sys

assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
assert sys.dont_write_bytecode and __debug__
here = Path(__file__).resolve().parent
p = here.parents[2]
inputs = {}


def pin(name, expected=None):
    file = (p / name).resolve()
    assert file.is_relative_to(p.parent)
    with file.open("rb") as handle:
        value = hashlib.file_digest(handle, "sha256").hexdigest()
    if expected is not None:
        assert value == expected, name
    inputs[name] = value
    return file


def rows(name, expected):
    with pin(name, expected).open(encoding="ascii", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def document(name, expected=None):
    return json.loads(pin(name, expected).read_bytes())


def require(name, *phrases):
    text = pin(name).read_text(encoding="utf-8")
    assert all(phrase in text for phrase in phrases), name


# Verify the actual R37 implementation chain, including where historical keys were gated.
require("ideas/round37/retest/primary.py", "prices,coverage=prior(c,r29,r27,rules)")
require("ideas/round37/retest/pricing.py", 'r29["stock"]', 'r29["offered"]')
require("ideas/round29/retest/primary.py", "days.older()")
require("ideas/round27/retest/daycache.py", "self.c.previous()[0]")
require("source/costs.py", "missing.py", "['reuse'](None)")
require("continuation/missing.py", "library(nominations())", "Limited-sales.csv", "Opportunities.csv")
require("continuation/fixed.py", "if k not in wanted:continue", "affordable/Sales.csv")
require("../selection_gap/Plan.md", "including and excluding the actual pick", "non-null features")
require("../Study.md", "$0.0031 each way")
require("timing/Plan.md", "same coin at the same UTC hour")
for path in ("source/Plan.md", "lookup/README.md", "robustness/round29/Scope.md",
             "ideas/round39/Plan.md", "../teams/quantity_hold/Plan.md", "../selection_gap/Peers.md"):
    pin(path)

release = document("ideas/round37/Release.json")["files"]
inventory = pin("ideas/round37/recovery/inventory.py", release["recovery/inventory.py"])
prior = runpy.run_path(str(inventory))["inventory"]()
stock, shared, statuses = prior
assert (len(stock), len(shared), len(statuses)) == (11024, 3560, 11635)
assert stock | shared == set(statuses)
for row in rows("ideas/round37/retest/New.csv", release["retest/New.csv"]):
    key = tuple(row[k] for k in ("feed", "micro", "decision", "symbol"))
    assert key not in statuses and Decimal(row["cap"]) == Decimal("0.62")
    statuses[key] = row["status"]
assert len(statuses) == 12666

symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
feeds = ("kucoin", "binance")
end = datetime.fromisoformat("2026-12-01T00:00Z")
source = document("source/Choices.json")["files"]["Picks.csv"]
target, selected = set(), set()
late = Counter()
for i, row in enumerate(rows("source/Picks.csv", source)):
    d = datetime.fromisoformat(row["decision"])
    assert d == datetime.fromisoformat("2025-08-01T00:00Z") + timedelta(hours=6*i)
    for f in feeds:
        if not row[f]:
            continue
        assert row[f] in symbols
        if d + timedelta(hours=25) >= end:
            late[f] += 1
            continue
        for m in ("0", "200"):
            selected.add((f, m, row["decision"], row[f]))
            target.update((f, m, row["decision"], name) for name in symbols)
assert i + 1 == 1948 and selected == shared
gaps = target - statuses.keys()
assert len(target) == 24920 and len(gaps) == 17412

# Main, support and affordable sales, with full-cap provenance from prior settled cash.
additional = {}
seen = set()
for path, checksum in (
    ("Sales.csv", "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925"),
    ("support/Sales.csv", "e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33"),
    ("affordable/Sales.csv", "61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0")):
    previous, latest, found = {}, {}, set()
    for row in rows(path, checksum):
        period = row.get("period", row.get("span"))
        if period == "early" or row["micro"] not in ("0", "200"):
            continue
        account = period, row.get("rule", row.get("strategy")), row["micro"]
        assert row["decision"] > latest.get(account, "")
        latest[account] = row["decision"]
        full_cap = previous.get(account, Decimal(8)) >= Decimal("6.20")
        previous[account] = Decimal(row["settled"])
        key = "kucoin", row["micro"], row["decision"], row["symbol"]
        if full_cap and key in gaps:
            assert key not in selected
            found.add(key)
    additional[path] = {"distinct": len(found), "incremental": len(found - seen)}
    seen.update(found)

# Verify shared venue, sizing and order constraints before reusing historical refusals.
qh = "../teams/quantity_hold/"
margin = "../runs/brief29/margin/"
legacy = document(qh + "Receipt.json")
pin(qh + "Source.json", legacy["source"])
pin(qh + "Rules.json", legacy["outputs"]["Rules.json"])
pin(qh + "replay.py", "361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4")
pin(margin + "check.py", "d02bdbdb044310bda85ac31fcddd1375b86ac53badae082e0fe9552f417c8bc9")
require(qh + "replay.py", 'FEE = D(".001")', 'D(".62"), D(".42")',
        "def size(cash, ref, rule, bp, fractional=False)", "rule.step*(ONE+FEE)", "stress_why")
require(margin + "check.py", "import replay as v", "v.ticked(ref,rule,10,True)",
        "n=(cap-x)//cost", "v.bounds(rule,buy,units,False)", "v.bounds(rule,stress,units,False)")
require("common.py", inputs[qh + "Rules.json"], inputs[margin + "check.py"])
refusals = {}
for row in rows(qh + "Reviews.csv", legacy["outputs"]["Reviews.csv"]):
    if not row["case"].endswith("/10/lot") or row["stage"] not in ("close", "open"):
        continue
    key = "kucoin", "0", row["decision_utc"], row["symbol"]
    if key not in target or Decimal(row["cap"]) != Decimal("0.62"):
        continue
    assert row["disposition"] in ("base_min", "lot_floor")
    value = row["stage"], row["disposition"]
    assert refusals.setdefault(key, value) == value
    if key in statuses:
        assert statuses[key] == row["stage"]
extra = {k: v for k, v in refusals.items() if k in gaps}
assert not seen.intersection(extra)
assert len(extra) == 50 and len(seen) == 379
assert {k for k in extra if k in selected} == set()
remaining_qh_sales = {
    ("kucoin", "0", r["decision_utc"], r["symbol"])
    for r in rows(qh + "Sales.csv", legacy["outputs"]["Sales.csv"])
    if r["case"].endswith("/10/lot") and Decimal(r["cap"]) == Decimal("0.62")}
assert not (remaining_qh_sales & gaps - seen)
lots = document(margin + "Lots.json", document(margin + "Summary.json")["log"])
for fee in ("0", "200"):
    assert not ({("kucoin", fee, row[0], row[1]) for row in lots[fee]["active"]} & gaps - seen)

report = {"inputs": inputs, "original_picks_in_horizon": len(selected)//2,
          "late_nonblank_by_feed": dict(late), "all_assets_both_fees": len(target),
          "overlap_with_prior": len(target) - len(gaps), "outside_R37": len(gaps),
          "extra_sales_by_archive": additional, "extra_sale_keys": len(seen),
          "extra_zero_charge_refusals": len(extra),
          "stage_counts": dict(Counter(v[0] for v in extra.values())),
          "reasons": dict(Counter(v[1] for v in extra.values())),
          "keys": [list(k) + list(extra[k]) for k in sorted(extra)],
          "key_fields": ["feed", "micro", "decision", "symbol", "stage", "reason"]}
body = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
output = here / "Check.json"
if sys.argv[1:] == ["save"]:
    with output.open("xb") as stream:
        stream.write(body)
else:
    assert not sys.argv[1:]
assert output.read_bytes() == body
print({k: v for k, v in report.items() if k not in ("inputs", "keys")})
print(hashlib.sha256(body).hexdigest())
