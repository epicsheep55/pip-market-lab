"""Preserve the exact sign for the fixed PIP-167 bill sensitivities."""
from collections import Counter
import csv
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "Results.json"
PIN = "fec12046e899c3aab4e5cc9b3bbe60cbca811e55505a4a35fb5fd2668aae56e6"


def rebuild():
    data = PRIOR.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("Archive changed")
    result = json.loads(data)
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("lens", "rule", "account", "scenario", "extra_per_decision_usd",
                     "decisions", "exact_delta_cents", "delta_usd_6", "status"))
    counts, near = Counter(), []
    for lens, by_rule in result["paths"].items():
        for rule, record in by_rule.items():
            summaries = {name: item["summary"] for name, item in record["accounts"].items()}
            summaries["independent_sleeves"] = record["independent_sleeves"]
            for name, summary in summaries.items():
                if summary is None:
                    continue
                for model, costs in summary["costs"].items():
                    for extra in (0, 1, 5):
                        n = summary["decisions"]
                        delta = Fraction(costs["change_cents_exact"]) - 100 * extra * n
                        direct = (summary["mark_cents"] - summary["opening_cents"]
                                  - Fraction(costs["bill_cents_exact"]) - 100 * extra * n)
                        if direct != delta:
                            raise ValueError("Cost mismatch")
                        sign = "gain" if delta > 0 else "loss" if delta < 0 else "flat"
                        dollars = Decimal(delta.numerator) / Decimal(100 * delta.denominator)
                        row = (lens, rule, name, model, extra, n, str(delta), f"{dollars:.6f}", sign)
                        writer.writerow(row)
                        counts[sign] += 1
                        if 0 < abs(delta) < Fraction(1, 2):
                            near.append(row)
    if sum(counts.values()) != 306 or len(near) != 2 or any(
            row[1:7] != ("trail_1", "bizzy", "uniform", 1, 1, "-29/108") for row in near):
        raise ValueError("Unexpected precision boundary or scenario set")
    table = output.getvalue().encode()
    receipt = dict(interpretation="Repeated scenarios. No frequency or execution inference.",
                   rows=sum(counts.values()), smaller_than_half_cent=near,
                   sha256={"Results.json": PIN, "Signed.csv": sha256(table).hexdigest(),
                           **{name: sha256((HERE / name).read_bytes()).hexdigest()
                              for name in ("Plan.md", "signed.py")}})
    return {"Signed.csv": table, "Receipt.json": (json.dumps(receipt, sort_keys=True,
                                                           indent=2) + "\n").encode()}


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--record"]):
        raise SystemExit("No options are needed for verification.")
    files = rebuild()
    if sys.argv[1:]:
        if any((HERE / name).exists() for name in files):
            raise SystemExit("Preserve the archived result")
        for name, content in files.items():
            with (HERE / name).open("xb") as dest:
                dest.write(content)
    for name, content in files.items():
        if (HERE / name).read_bytes() != content:
            raise SystemExit(name + " changed")
    print("Matched all 306 exact cost scenarios including both sub-cent display cases.")
