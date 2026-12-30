"""Read-only comparison of the critic's settled records against the lead report."""
from fractions import Fraction
import json
import pathlib
import runpy
import sys

assert sys.version_info[:2] == (3,12) and __debug__
here = pathlib.Path(__file__).resolve().parent
sources = runpy.run_path(str(here/"source.py"))
save, digest = sources["save"], sources["digest"]
read = lambda path:json.loads((here/path).read_bytes())
ledger = read("Ledger.json")
results = read("../Results.json")
checks = []
for row in results["paths"]:
    other = ledger["paths"]["/".join(row[k] for k in ["rule","window","case"])]
    pairs = [(row[k],other[k]) for k in ["net","cash","gross","without_best","wins"]]
    pairs.extend([(row["fixed"]+row["other_cost"],other["cost"]),(row["sales"],other["n"]),
                  (row["ordinary_or_stop"],other["ordinary_or_stopped"])])
    assert all(a==b for a,b in pairs)
    checks += pairs
assert len(results["paths"])==len(ledger["paths"])==32
count = 0
for row in read("../Comparisons.json"):
    if row["rule"]!="both":
        continue
    other = ledger["attribution"][row["window"]+"/"+row["case"]]
    pairs = [(row["delta_net"],other["delta"]), (row["delta_gross"],other["gross_change"]),
             (row["saved_cost"],other["charges_saved"]),
             (row["thinned_original"],float(Fraction(other["equal_count_original_expected"])))]
    for lead, critic in (("only_original","original_only"),("only_changed","both_only"),
                         ("both_changed","common_both"),("both_original","common_original")):
        group = row["paired_entries"][lead]
        pairs.extend([(group[k],other[critic][k]) for k in ["net","gross"]])
        pairs.append((group["sales"],other[critic]["n"]))
    assert all(abs(a-b)<1e-8 for a,b in pairs)
    checks += pairs
    count += 1
assert count==8
files = ["Design.md","Review.md","Seal.json","source.py","Calendar.json","check.py","Ledger.json",
         "examples.py","ExamplesSeal.json","Correction.md","Counterexamples.json","reconcile.py",
         "../Receipt.json","../Sales.csv","../Results.json","../Comparisons.json"]
result = dict(sha256={name:digest(here/name) for name in files}, comparison_fields=len(checks),
              paths=len(results["paths"]), candidate_comparisons=count,
              max_abs_difference_microdollars=max(abs(a-b) for a,b in checks),
              mismatches_above_1e_minus_8_microdollars=0)
save("Receipt.json",result)
print("Cross-checked",len(checks),"reported fields.")
