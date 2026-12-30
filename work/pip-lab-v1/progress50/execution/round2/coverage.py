"""Match immutable spot product, lot and date receipts. No strategy or account replay."""
from collections import Counter, defaultdict
from datetime import datetime, UTC
from decimal import Decimal as D
import csv
import hashlib
import json
from pathlib import Path
import sys

assert sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and __debug__
here = Path(__file__).resolve().parent
study = here.parents[1]
lab = study.parent
teams = lab / "teams"


def verified(p, digest):
    with p.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == digest, p.name
    return p


def data(p):
    return json.loads(p.read_bytes())


def rows(p):
    with p.open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


# Confirm the price series and venue, using every archived request path.
screen = data(study / "Screen.json")
nom = data(verified(study / "Nominated.json", screen["nominated"]))
archive = lab / "venue_public"
independent = data(teams / "venue_archive_check/Verified-20261228T231500Z.json")
assert independent["complete_coverage"] and independent["all_raw_reproduced"]
manifest = data(verified(archive / "Manifest.json", independent["manifest_sha256"]))
freeze = data(verified(archive / "Freeze.json", independent["freeze_sha256"]))
collector = verified(archive / "collect.py", freeze["files"]["collect.py"])
assert "HOST='api.kucoin.com'" in collector.read_text(encoding="utf-8")
assert nom["archive"] == {s:r["sha256"] for s, r in independent["markets"].items()}
counts = Counter()
for row in independent["ledger"]:
    f = row["file"]
    assert row["record_sha256"] == manifest["records"][f]
    page = data(verified(archive / "records" / f, manifest["records"][f]))
    s = page["symbol"]
    assert manifest["files"][s + ".csv"] == nom["archive"][s]
    assert page["path"] == (f"/api/v1/market/candles?symbol={s}-USDT&type=1hour"
                            f"&startAt={page['start']}&endAt={page['stop']-1}")
    counts[s] += 1
assert counts == {s:9 for s in nom["archive"]} and counts.total() == 63

# Use only the independent snapshot's pre-existing quantity tests.
ref = teams / "spot_fit_213"
pins = data(ref / "Receipt.json")["sha256"]
def snapshot(name):
    return verified(ref / name, pins[name])

quotes = data(snapshot("kucoin_quotes.json"))
assert quotes["url"] == "https://api.kucoin.com/api/v1/market/allTickers"
asof = datetime.fromtimestamp(quotes["time"] / 1000, UTC)
terms = data(snapshot("kucoin_rules.json"))
assert terms["url"] == "https://api.kucoin.com/api/v2/symbols"
review = data(snapshot("verify/Summary.json"))["KuCoin"]["assets"]
limits = data(teams / "quantity_hold/Rules.json")
assert set(limits) == set(counts)
for item in terms["items"]:
    s = item["baseCurrency"]
    assert item["symbol"] == s + "-USDT" and item["quoteCurrency"] == "USDT"
    assert D(item["baseMinSize"]) == D(limits[s]["minimum"])
    assert D(item["baseIncrement"]) == D(limits[s]["step"])
    assert D(item["priceIncrement"]) == D(limits[s]["tick"])

grid = defaultdict(set)
lot = {}
for r in rows(snapshot("Sizing.csv")):
    if r["venue"] != "kucoin":
        continue
    s = r["base"]
    passed = r["quantity_both_sides_and_stress"] == "True"
    if r["cents"] == "62":
        assert D(r["qty"]) == D(review[s]["q62"])
        assert passed == (review[s]["first_ready_cents"] is not None)
        if passed:
            lot[s] = D(r["qty"])
    if passed and D(r["entry_gross"]) >= D(".42"):
        grid[s].add(D(r["qty"]))
assert set(lot) == {"BNB","BTC","ETH","SOL","XRP"}
assert D(review["ZEC"]["min_gross_without_fee"]) == D(".803209")

def key(row):
    return row["rule"], row["span"], row["micro"]

selected = {(name,span,micro) for name in ("robustness/omit_jump","costs/impulse")
            for span in ("all","recent") for micro in ("0","200")}
accounts = {key(r): r for r in rows(verified(study / "Accounts.csv", screen["accounts"]))
            if key(r) in selected}
assert accounts.keys() == selected
sizes = defaultdict(dict)
dates, lots, matched = set(), set(), set()
for r in rows(verified(study / "Sales.csv", screen["trades"])):
    k = key(r)
    if k not in selected:
        continue
    s, u = r["symbol"], D(r["units"])
    t = (s, r["entry"], r["exit"])
    assert datetime.fromisoformat(t[2]) < asof
    assert t not in sizes[k]
    sizes[k][t] = u
    dates.add(t)
    lots.add((*t,u))
    if u == lot.get(s):
        matched.add((*t,u))
assert (len(dates),len(lots),len(matched)) == (225,289,3)
assert {(m[0],m[-1]) for m in matched} == {("SOL",D(".010"))}
shared = set.intersection(*[{(*t,u) for t,u in book.items() if t[0] == "ZEC"}
                            for k,book in sizes.items() if k[1] == "all"])
assert min(shared) == ("ZEC","2025-08-27T01:00Z","2025-08-28T01:00Z",D(".0143"))
print("Earliest shared ZEC quantity and window",min(shared))
print("KuCoin snapshot",quotes["time"],"Distinct dated intervals",len(dates),
      "Distinct lots with intervals",len(lots),"Same 62-cent quantity",len(matched))
print("Rule, span, setting, purchases, size failures, pair passed at 62, quantity matched at 62, grid match, resized")
for k in sorted(selected):
    name,span,micro = k
    positions = sizes[k]
    baseline = sizes[name,span,"0"]
    assert positions.keys() == baseline.keys()
    assert len(positions) == int(accounts[k]["sales"])
    assert {t[0] for t in positions} - lot.keys() == {"ZEC"}
    print(*k,len(positions),accounts[k]["size_fail"],
          sum(t[0] in lot for t in positions),
          sum(u == lot.get(t[0]) for t,u in positions.items()),
          sum(u in grid[t[0]] for t,u in positions.items()),
          sum(u != baseline[t] for t,u in positions.items()))

# These studies contain conditional estimates or pool calculations with USDC.
# A different venue, product and settlement currency already disqualify a join.
pool = teams / "onchain/quotes"
audit = data(pool / "report.json")
cases = list(rows(verified(pool / "sources/Cases.csv",
                           audit["rules"]["source_sha256"]["outputs/Pip-Leap/Depth/Cases.csv"])))
assert {r["coin"] for r in cases} == {"JUP","PYTH","RAY"}
assert {r["path"] for r in cases} == {"direct","bridge"}
assert any("WSOL-USDC" in r["entry_failure"] for r in cases)
sample = audit["overlapping_size_stress_micros"]["620000"]
assert (sample["complete"],sample["missing_open"],sample["unpriced_path"]) == (25,30,11)
assert {e["asset"] for e in data(lab / "runs/day_close/Coverage.json")["examples"]} == {"JUP","RAY"}
print("The cited Solana quotes and pool paths do not document KuCoin spot execution.")
