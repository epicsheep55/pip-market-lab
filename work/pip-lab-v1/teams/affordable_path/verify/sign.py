"""Check this review's links, hashes and totals after the three offline comparisons."""
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]


def safe(path):
    result = path.resolve()
    if not result.is_relative_to(BASE) or not result.is_file():
        raise ValueError("missing or out-of-scope evidence link")
    return result


def record(file):
    return json.loads(safe(HERE/file).read_bytes())


def sha(file):
    return hashlib.sha256(safe(HERE/file).read_bytes()).hexdigest()


if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3,12)):
    raise ValueError("Use Python 3.12 -B -I -S")
report = (HERE/"Review.md").read_text(encoding="utf-8")
linked = {unquote(x.split("#",1)[0]) for x in re.findall(r"\]\(([^)]+)\)",report)}
matched = record("Comparison.json")
if matched["differences"] or matched["fields_compared"]!={"Costs.json":105,"Evidence.json":366}:
    raise ValueError("lead mismatch")
for k,v in matched["sha256"].items():
    if v!=sha(("../" if k in ("Costs.json","Evidence.json") else "")+k):
        raise ValueError(k)
for phase, window in record("Calculation.json")["windows"].items():
    totals = window["series"]["lower"]
    series = [totals[k] for k in ("net","sol","credits","debits","trim_net")]
    series.extend([window["series"]["standard"]["net"],window["lower_by_month"]["remaining_net"]])
    for scenario in record("Supplement.json")["phases"][phase]["lamports_per_leg"].values():
        series.append(scenario["arithmetic_net"])
        if scenario["funding_failure"] is not None:
            raise ValueError("missing funded result")
    for amount in series:
        if f"${abs(amount)/1000000:.6f}" not in report:
            raise ValueError("review amount missing")
for s, data in record("Supplement.json")["pooled_scale_only"].items():
    if "$"+data["minimum"] not in report:
        raise ValueError(s)
published = ["Before.json","Calculation.json","Receipt.json","Scope.md","verify.py","SupplementBefore.json",
             "Supplement.json","SupplementPlan.md","SupplementReceipt.json","supplement.py","Review.md",
             "reconcile.py","Comparison.json","sign.py"]
seal = dict(study="PIP-193", role="independent reconstruction and challenge", python=sys.version.split()[0],
            sha256={n:sha(n) for n in published}, linked_evidence={n:sha(n) for n in sorted(linked)},
            fields_matched=sum(matched["fields_compared"].values()), differences=0)
receipt = HERE/"Signed.json"
data = (json.dumps(seal, sort_keys=True, indent=2)+"\n").encode()
if not receipt.exists():
    with receipt.open("xb") as f:
        f.write(data)
if receipt.read_bytes()!=data:
    raise ValueError("review or links changed")
print("Review checks passed",len(linked),"links",sha(receipt))
