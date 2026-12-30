"""Post-score accounting on frozen rows. No price input, new signals or optimization."""
import csv
import hashlib
import json
from pathlib import Path

base = Path(__file__).resolve().parent


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


receipt = json.loads((base / "Receipt.json").read_bytes())
for file, expected in receipt["sha256"].items():
    if sha(base / file) != expected:
        raise ValueError("changed " + file)
with (base / "Sales.csv").open(encoding="ascii", newline="") as stream:
    rows = list(csv.DictReader(stream))
report = json.loads((base / "Results.json").read_bytes())
summaries = []
for result in report["paths"]:
    if result["case"] != "standard":
        continue
    group = [x for x in rows if x["window"] == result["window"] and x["case"] == "standard"]
    if len(group) != result["sales"] or any(int(x["stake"]) != 620000 for x in group):
        raise ValueError("different ledger size")
    count = len(group)
    last_occupied = -1
    disjoint = []
    for x in sorted(group, key=lambda r: int(r["sale"])):
        earliest = int(x["decision"]) - 1200 * 3600
        if earliest > last_occupied:
            disjoint.append(int(x["decision"]))
            last_occupied = int(x["sale"])
    # Greedy earliest finish is maximal for unweighted disjoint intervals.
    gross = sum(int(x["gross_pnl"]) for x in group)
    after = sum(int(x["net_pnl"]) for x in group)
    fixed = count * 2 * result["fee"]
    pre_fixed = after + fixed
    max_for_gain = (pre_fixed - 1) // (2 * count) if pre_fixed > 0 else None
    if max_for_gain is not None:
        if not (pre_fixed - 2 * count * max_for_gain > 0 >= pre_fixed - 2 * count * (max_for_gain + 1)):
            raise ValueError("fee boundary")
    if (after, gross, fixed) != (result["net"], result["gross"], result["fixed"]):
        raise ValueError("reconciliation")
    summaries.append(dict(window=result["window"], sales=count, gross=gross, net=after,
                          net_after_fixed_alone=gross-fixed, net_before_fixed_at_20bp_each_way=pre_fixed,
                          max_fixed_per_leg_for_strict_gain_at_20bp=max_for_gain,
                          max_disjoint_lookback_to_sale=len(disjoint), chosen_decision_times=disjoint))
evidence = dict(method="Post-score arithmetic on fixed ledgers. Amounts in millionths of USD, UTC seconds.",
                script_sha256=sha(Path(__file__)), receipt_sha256=sha(base / "Receipt.json"), windows=summaries)
content = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode("ascii")
dest = base / "Details.json"
if not dest.exists():
    with dest.open("xb") as stream:
        stream.write(content)
if dest.read_bytes() != content:
    raise ValueError("different details")
print(content.decode("ascii"))
