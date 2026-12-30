"""PIP-208 post hoc terminal inventory replication with no fee double counting."""
from pathlib import Path
from fractions import Fraction as F
from math import floor
from hashlib import sha256
import sys
import json

here = Path(__file__).resolve().parent
lab = here.parents[2]
data = (lab / "sol_case/Ledger.json").read_bytes()
plan = (here / "PassivePlan.md").read_bytes()
assert sys.version_info[:2] == (3, 12)
assert sha256(data).hexdigest() == "5a441297421eaef89258e2d8ebf90e6f1e9f1e76ed3dcf7e03c42893ab07081d"
assert sha256(plan).hexdigest() == "0faf64c0c961706de9cdf1e3a014949e96fd464e52216a27dc3b13af592a95a0"
ledger = json.loads(data)
ticket = 400_000
cash = 6_474_900
gas = 10_000_000
end = 6_119  # cents per SOL
keep = F(999, 1000)


def series(group):
    rows = ledger["8000000/full/standard/" + group]
    changes = []
    for row in rows:
        e, x = (F(p, 100_000_000) for p in row[4:6])
        units = floor(ticket * 1_000 * keep / e)
        changes.append(floor(units * x * keep / 1_000) - ticket)
    return changes


def mark(n, delta, fee):
    return cash + delta + (gas - 2 * n * fee) * end // 100_000


active = series("seller")
passive = series("passive")
assert len(active) == 18 and len(passive) == 1
assert ledger["8000000/full/standard/passive"][0][5] == end * 1_000_000
all_gain = sum(active)
trim_gain = all_gain - max(active)
one_gain = sum(passive)


def compare(fee):
    return {"seller": mark(18, all_gain, fee), "except_best": mark(17, trim_gain, fee),
            "passive": mark(1, one_gain, fee)}


passing = []
passing_without = []
for fee in range(50_001):
    row = compare(fee)
    if row["seller"] > row["passive"]:
        passing.append(fee)
    if row["except_best"] > row["passive"]:
        passing_without.append(fee)
last = max(passing, default=None)
assert passing == list(range(last + 1))
result = {
    "sha256": {name: sha256(raw).hexdigest() for name, raw in
               [("PassivePlan.md", plan), ("passive.py", Path(__file__).read_bytes()), ("Ledger.json", data)]},
    "changes_micro_usdc_before_mark": [all_gain, trim_gain, one_gain],
    "untouched_microdollars": mark(0, 0, 0), "cash_only_microdollars": 8_000_000,
    "max_fee_seller_beats_passive": last,
    "max_fee_without_best": max(passing_without, default=None),
    "marked_microdollars": {str(k): compare(k) for k in sorted({0, 5_000, last, last + 1, 50_000})}
}
payload = (json.dumps(result, indent=2) + "\n").encode("ascii")
out = here / "Passive.json"
if sys.argv[1:] == ["record"]:
    with out.open("xb") as fp:
        fp.write(payload)
elif sys.argv[1:] != ["check"]:
    raise SystemExit("Use record once or check to verify")
assert out.read_bytes() == payload
print(payload.decode("ascii"))
