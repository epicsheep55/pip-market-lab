"""Reconcile the independent addendum without replacing the prior audit."""
import csv
from fractions import Fraction as Q
from hashlib import sha256
import json
from pathlib import Path
import sys

if not __debug__ or sys.version_info[:2] != (3,12):
    raise SystemExit("Use Python 3.12 with assertions enabled")
root = Path(__file__).resolve().parent
for line in (root/"review/Immediate.sha256").read_text().splitlines():
    digest, rel = line.split("  ")
    assert sha256((root/"review"/rel).read_bytes()).hexdigest() == digest
prior = json.loads((root/"audit.json").read_bytes())
for name,digest in prior["hashes"].items():
    assert sha256((root/name).read_bytes()).hexdigest() == digest
lead = json.loads((root/"proof.json").read_bytes())
review = json.loads((root/"review/immediate.json").read_bytes())
rows = {(r["name"],r["costs"],r["peak"]):r for r in lead["cases"]}
with (root/"frontier.csv").open() as f:
    bounds = list(csv.DictReader(f))
immediate = set()
missing = set()
for costs in lead["hurdles"]:
    for b in review[costs]["boundaries"]:
        r, = [r for r in bounds if r["costs"]==costs and r["peak_ratio"]==b["k"]
              and r["earlier_growth_usd"]=="8.000000"]
        t = b["tests"][0]
        assert b["min_h_integer_mark"] == Q(r["first_high_whole_micro_peak_usd"])*10**6
        for key,field in (("h","first_high_usd"),("growth","growth_usd"),
                          ("operating","operating_usd"),("cash_floor","cash_lock_usd"),
                          ("minimum_seed","min_seed_usd"),("eligible","realized_usd"),
                          ("new_high_gain","post_failure_new_high_usd")):
            assert t[key] == Q(r[field])*10**6
        assert t["seed_cap_with_one_micro_locked"]+1 == t["minimum_seed"]
        immediate.add((costs,b["k"]))
    for c in review[costs]["controls"]:
        peak = 1000*10**6*Q(c["k"])
        r = rows["unknown_fresh",costs,peak]
        assert r["ending_cash"] == c["cash_with_sale_missing"]
        assert r["ending_equity"] == c["equity_with_sale_missing"] is None
        assert r["events"][-1]["halted"] == c["halt_given_nonnegative_unlevered_position"]
        s = r["events"][-1]["sale"]
        for key,field in (("units","q_ticks"),("buy_fee","buy_fee"),("debit","debit"),
                          ("mark","mark"),("pnl","realized"),("net","proceeds")):
            assert c["missing_fresh_sale"][key] == s[field]
        assert r["seed_capacity"] == c["restart_capacity_all_controls"]
        for name,key in (("flat","flat_cash"),("cash","idle_cash"),("stale_gain","stale_cash")):
            control = rows[name,costs,peak]
            assert control["ending_cash"] == c[key] and control["seed_capacity"] == 0
        missing.add((costs,c["k"]))
assert len(missing) == len(immediate) == 4
summary = dict(total_minima_matched=len(immediate)+prior["matched_delayed_minima"],
               total_paths_matched=len(missing)+prior["matched_controls"]+prior["overlapping_paths"],
               newly_matched_immediate_minima=len(immediate),
               newly_matched_missing_fresh_sales=len(missing),
               previously_counted_controls_rechecked=prior["matched_controls"],
               hashes={n:sha256((root/n).read_bytes()).hexdigest() for n in
                  ("audit.json","review/Immediate.sha256","archive_check.py","supplement.py")})
assert summary["total_minima_matched"]==8 and summary["total_paths_matched"]==40
blob = (json.dumps(summary,indent=2,sort_keys=True)+"\n").encode()
out = root/"addendum.json"
if sys.argv[1:]==["--write"] and not out.exists():
    with out.open("xb") as f:
        f.write(blob)
assert out.read_bytes() == blob
print(blob.decode())
