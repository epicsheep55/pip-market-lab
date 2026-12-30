"""Check the independent reproductions and the unchanged first comparison."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def read(relative):
    return json.loads((HERE / relative).read_bytes())


def replay():
    for name, *args in (("checks.py",), ("costs/check.py",), ("precision/signed.py",),
                        ("critic/subcent.py",), ("critic/check_precision.py", "--verify", "1")):
        outcome = subprocess.run([sys.executable, "-I", "-S", "-B", str(HERE / name), *args],
                                 stdout=subprocess.PIPE, text=True)
        if outcome.returncode:
            raise SystemExit(f"{name} failed. {outcome.stdout}")
        print(f"Matched {name}")
    initial = read("critic/Match-1.json")
    signed = read("critic/Signed.json")
    precise = read("critic/Precision-1.json")
    cost = read("costs/Check.json")
    lead = read("Receipt.json")
    if (initial["checked"] != 1312 or len(initial["mismatches"]) != 2
            or signed["numerical_mismatches"] or signed["signed_charge_checks"] != 204
            or precise["observed_rows"] != precise["expected_rows"] or precise["deviations"]
            or precise["observed_rows"] != 306 or cost["calculated_fields_matched"] != 1512):
        raise ValueError("Independent evidence changed")
    files = ("Results.json", "Decisions.csv", "Receipt.json", "critic/Independent.json",
             "critic/Match-1.json", "critic/Signed.json", "critic/Precision-1.json",
             "precision/Receipt.json", "precision/Signed.csv", "costs/Receipt.json",
             "costs/Check.json", "verify.py", "README.md")
    return {
        "study": "PIP-167", "date_utc": "2026-12-28", "python": sys.version.split()[0],
        "claim": "Account mark comparison only. No sale proceeds established.",
        "scope": lead["history"]["continuous"], "coverage": {
            key: lead[key] for key in ("scheduled", "observed", "missing")},
        "first_rounding_disagreements_preserved": len(initial["mismatches"]),
        "exact_extra_charge_comparisons": signed["signed_charge_checks"],
        "signed_rows_matched": precise["observed_rows"],
        "independent_cost_fields_matched": cost["calculated_fields_matched"],
        "tested_synthetic_histories": lead["controls"]["exhaustive"]
            + lead["controls"]["direct_boundaries"],
        "sha256": {path: hashlib.sha256((HERE / path).read_bytes()).hexdigest() for path in files},
    }


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--record"]) or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 with no arguments for verification")
    rendered = (json.dumps(replay(), indent=2, sort_keys=True) + "\n").encode()
    receipt = HERE / "Verified.json"
    if sys.argv[1:]:
        with receipt.open("xb") as file:
            file.write(rendered)
    if receipt.read_bytes() != rendered:
        raise SystemExit("Verification differs from the original release")
    print("PIP-167 matched. Two archived signed-zero differences remain visible.")
