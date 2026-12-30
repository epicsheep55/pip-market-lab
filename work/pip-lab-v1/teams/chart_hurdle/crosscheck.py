"""Read-only comparison of the two separately sealed PIP-110 calculations."""
from fractions import Fraction as Q
from hashlib import sha256
import json
from pathlib import Path
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Requires standalone Python 3.12 -I -S -B")

root = Path(__file__).resolve().parent


def read(name, digest):
    data = (root/name).read_bytes()
    assert sha256(data).hexdigest() == digest, name
    return data


lead = json.loads(read("Proof.json", "06d649ab016c94644624d9d2fd2573fda0e3f725753d015689e5c2041646c382"))
pins = json.loads(read("Seal.json", lead["seal"]))
for file, key in (("compare.py","calculator"), ("test_hurdle.py","checker"), ("Plan.md","plan")):
    read(file, pins[key])
manifest = read("critic/SHA256SUMS", "6820dd32e6796f01bac743d6c4d8a20e737ecac4c0242aca5229f3889ccda86f")
for line in manifest.decode("ascii").splitlines():
    digest, file = line.split()
    assert file in {"proof.json", "Review.md", "Scope.md", "check.py"}
    read("critic/"+file, digest)
other = json.loads(read("critic/proof.json", "c5c3bfd948d3cc8e7dbf57ec74b396f3337721fcdf35d35d8036cd784b9c8bf6"))
assert lead["proposal_verdicts"] == other["proposal_checks_on_same_grid"] == other["principal_checks"] == 6000015
labels = {0:"none", 298:"target", 516:"tracker", 591:"bridge", 809:"both"}
rows = {(r["setup"],r["mode"]):r for r in lead["rows"]}
assert len(rows) == len(lead["rows"]) == len(other["cases"]) == 15
checked = 0
for other_row in other["cases"]:
    row = rows.pop((labels[other_row["total_bytes"]], other_row["mode"]))
    for a,b in (("cap_micro","cap_micro"), ("opening_floor","opening_minimum_micro"),
                ("first_above","first_valid_principal"), ("required_principal_for_gain","first_profit_micro_before_cap"),
                ("best_ratio","minimum_chart_ratio_at_cap")):
        assert row[a] == other_row[b]
    assert Q(row["deposit_micro"]) == Q(other_row["setup_usd"])*10**6
    first = row["first_above"]
    cap = row["cap_micro"]
    assert (cap if first else None) == other_row["last_valid_principal"]
    assert (cap-first+1 if first else 0) == other_row["count_principals"]
    assert row["counts"]["above"] == other_row["count_proposals"]
    if row["net_at_cap_micro"] is None:
        assert other_row["best_valid_opening_net_usd"] is None
    else:
        assert Q(row["net_at_cap_micro"]) == Q(other_row["best_valid_opening_net_usd"])*10**6
    for point in other_row["checks_including_out_of_domain_neighbors"]:
        p = point["principal_micro"]
        gross = (p*Q(other_row["effective_ratio"]))//1
        assert gross == point["gross_micro"]
        assert gross-p-Q(row["deposit_micro"])-6000 == Q(point["net_usd"])*10**6
        assert point["opening_room"] == (row["opening_floor"] <= p <= cap)
        assert point["all_numeric_tests"] == (first is not None and first <= p <= cap)
        checked += 1
assert not rows
w = lead["lot_counterexamples"]["six_decimal"]
v = other["rounding_challenge"]
assert [w[k] for k in ("p","cost","continuous_gross","token_atoms","discrete_gross")] == [
    v[k] for k in ("principal_micro","threshold_micro","scalar_gross_micro","whole_atoms","whole_lot_gross_micro")]
assert v["observed_net"] is None and other["observed_trades"] == 0
print("Both seals verified. All 15 cases,", checked, "boundary points and six-decimal witness agree.")
