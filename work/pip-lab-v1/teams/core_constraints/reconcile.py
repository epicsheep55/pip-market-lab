"""Check the overlap of independently computed PIP-42 outputs."""
from pathlib import Path
from fractions import Fraction as Q
from hashlib import sha256
import csv
import json
import sys

root = Path(__file__).resolve().parent
if not __debug__ or sys.version_info[:2] != (3,12):
    raise SystemExit("Use Python 3.12 with assertions enabled")
for line in (root/"review/SHA256SUMS").read_text().splitlines():
    digest, rel = line.split("  ")
    assert sha256((root/"review"/rel).read_bytes()).hexdigest() == digest
receipt = json.loads((root/"receipt.json").read_bytes())
for part in ("code","inputs","outputs"):
    for rel,digest in receipt[part].items():
        assert sha256((root/rel).read_bytes()).hexdigest() == digest

lead = json.loads((root/"proof.json").read_bytes())
critic = json.loads((root/"review/proof.json").read_bytes())
rows = {(r["name"],r["costs"],r["peak"]):r for r in lead["cases"]}
with (root/"frontier.csv").open() as stream:
    bounds = list(csv.DictReader(stream))
matched = set()
sales = 0
for costs,t in lead["hurdles"].items():
    c = critic[costs]
    assert c["ticket"] == t["seed"] and c["profit_needed"] == t["free_required"]
    assert c["working_cash"] == t["capital"] and c["quantity"] == t["solution"]["q_ticks"]
    assert c["maximum_actual_fraction_exposed_exclusive"] == t["initial_debit_share_must_be_below"]
    assert c["profit_at_adjacent_budgets"] == [x["realized"] for x in t["capital_neighbors"]]
    for peak,v in c["peaks"].items():
        row, = [r for r in bounds if r["earlier_growth_usd"] == "16.000000"
                and r["peak_ratio"] == peak and r["costs"] == costs]
        for field, key in [("min_h","first_high_usd"),("min_g","growth_usd"),
                           ("min_h_with_integer_mark","first_high_whole_micro_peak_usd"),
                           ("implied_floor","cash_lock_usd")]:
            assert v[field] == Q(row[key])*10**6
    for s in c["scenarios"]:
        name = ("witness" if s["h"] == 500_000_000 else
                "unknown_initial" if s["state"] == "unpriced" else f"prior_{s['pct']}pct")
        key = (name,costs,Q(s["peak_ratio"])*s["h"])
        r = rows[key]
        assert key not in matched
        matched.add(key)
        assert s["lock"] == r["floor"] and s["active_credit"] == r["fresh_credit"]
        assert s["survives_combined_zero"] != r["joint_total_loss_halt"]
        assert s["can_set_aside_minimum"] == (r["path_gate"]=="fundable")
        assert s.get("after_lost_minimum") == r["after_lost_seed"]
        assert s.get("settled",s.get("cash_after_shock",s["cash_pending_sale"])) == r["ending_cash"]
        if s["state"]=="halt":
            assert r["path_gate"]=="halt"
        for index,label in enumerate(("exposure","next_sale")):
            ref = s[label]
            trade = r["events"][index]["sale"] if index < len(r["events"]) else None
            if not ref:
                assert trade is None
                continue
            for field,key2 in (("units","q_ticks"),("pnl","realized"),("net","proceeds"),
                               ("gross","gross"),("debit","debit"),("buy_fee","buy_fee"),
                               ("sell_fee","sell_fee"),("mark","mark")):
                assert ref[field] == trade[key2], (key, field)
            sales += int(ref["state"]=="sold")
    for peak in (1_000_000_000,1_200_000_000):
        for name,key in (("flat","flat_pnl"),("cash","idle_pnl"),("stale_gain","simultaneous_pnl")):
            r = rows[name,costs,peak]
            assert r["fresh_net"]+r["at_failure_net"] == c[key] and r["fresh_credit"]==0

assert len(matched) == 24
assert len(rows) == 40 and len(bounds) == 8
summary = dict(paths_in_lead=len(rows), overlapping_paths=len(matched),
               matched_sales=sales, matched_controls=12, matched_delayed_minima=4,
               separate_immediate_minima=4, separate_missing_fresh_sales=4,
               actual_qualifications=0,
               hashes={p:sha256((root/p).read_bytes()).hexdigest() for p in
                       ("receipt.json","review/SHA256SUMS","reconcile.py")})
data = (json.dumps(summary,indent=2,sort_keys=True)+"\n").encode()
out = root/"audit.json"
if sys.argv[1:] == ["--write"] and not out.exists():
    with out.open("xb") as f:
        f.write(data)
assert out.read_bytes()==data
print(data.decode())
