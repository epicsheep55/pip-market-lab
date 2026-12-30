"""Verify the two authorized text changes from the first reviewed candidate."""
import csv
import hashlib
import json
import subprocess
import sys
from decimal import Decimal as D, getcontext
from math import prod
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
assert sys.argv[1:] in ([], ["published"])
getcontext().prec = 64
here = Path(__file__).resolve().parent
root = here.parent


def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


prior = here/"Check.json"
assert pin(prior) == "635fc04ae3eb992288afd607cb1390d04c6015b7dbc17b6fceae99732a59f913"
old = json.loads(prior.read_bytes())
assert pin(here/"check.py") == old["checker_sha256"]
subprocess.run([sys.executable, "-B", "-I", "-S", str(here/"check.py")], check=True)
for name, expected in old["sha256"].items():
    assert pin(root/name) == expected

page = root/"Preview-3885795655c3.html"
assert pin(page) == "3885795655c3dc38cf70ab0b19b2aa35c2ff35047e10e4d6b24ce1a2fefb0e91"
if sys.argv[1:]:
    assert (root/"Market.html").read_bytes() == page.read_bytes()
daily = json.loads((root/"independent/Daily.json").read_bytes())
records = list(csv.DictReader((root/"../../multi_asset/Adjusted.csv").read_text().splitlines()))
dates = [r["Date"] for r in records]
names = "XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
extra = {}
for interval in daily["intervals"]:
    idx = dates.index(interval["signal_date"])
    assert dates[idx+1] == interval["start"] and idx >= 252
    history = records[idx-199:idx+1]
    above = {s: 200 * D(history[-1][s]) > sum(D(r[s]) for r in history) for s in names + ["SPY"]}
    count = sum(above[s] for s in names)
    assert count == interval["count"] and above["SPY"] == interval["trend"]
    if above["SPY"] and count < 5:
        a, b = (D(records[dates.index(interval[k])]["SPY"]) for k in ["start", "end"])
        extra[interval["period"]] = b / a

sales = {}
for cost in ("low", "standard", "stress"):
    active = {}
    for strategy in ("breadth", "trend"):
        months = [m for m in daily["months"] if m["cost"] == cost and m["strategy"] == strategy]
        assert len(months) == 125
        active[strategy] = {m["period"] for m in months if m["active"]}
        if strategy == "breadth":
            sales[cost] = sum(m["sold"] for m in months)
            assert sales[cost] == 10 < 100
    assert active["breadth"] < active["trend"] and active["trend"] - active["breadth"] == set(extra)
assert "100 completed sales" in (root/"Plan.md").read_text(encoding="utf-8")
gain = 100 * (prod(extra.values()) - 1)
rose = sum(f > 1 for f in extra.values())
assert (len(extra), rose, round(gain, 2)) == (5, 4, D("12.84"))
addition = (
    '<p id="why" class="note"><strong>Why the sector check lagged</strong></p>'
    f'<p>The sector check kept the account in cash for {len(extra)} months when trend alone held SPY. '
    f'SPY rose in {rose} of those months and gained {gain:.2f}% across all {len(extra)} combined before costs. '
    'The rule also fell short of the research minimum of 100 completed sales.</p>\n'
)
anchor = '<p id="extra" class="small"></p>\n'
before = 'Breadth also requires five of the nine original sector funds above their own averages. Both hold cash otherwise.'
after = ('The sector check also requires at least five of the nine original sector funds above their own averages. '
         'Each rule holds cash when its conditions fail.')
previous = (root/"Preview-9947fdb0312e.html").read_bytes().decode("utf-8")
assert previous.count(anchor) == previous.count(before) == 1
assert previous.replace(anchor, anchor+addition).replace(before, after).encode() == page.read_bytes()
receipt = dict(script=pin(Path(__file__)), previous_check=pin(prior), review=pin(page),
               plan=pin(root/"Plan.md"), combined_percent=str(gain), positive=rose, extra_months=list(extra),
               breadth_sales=sales, threshold=100, only_checked_text_changes=True)
target = here/"Final.json"
data = (json.dumps(receipt, sort_keys=True, indent=2)+"\n").encode()
if not target.exists():
    with target.open("xb") as f:
        f.write(data)
assert target.read_bytes() == data
print("PASS", "published" if sys.argv[1:] else "preview", pin(target))
