"""Reconcile lead CSV and summary with separate calculations, read only."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from replicate import build
from tax_check import alternative

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent


def table(data):
    rows = list(csv.DictReader(StringIO(data)))
    keyed = {(int(r["cost_x"]), int(r["usd_per_ils_change_pct"]), int(r["years"]),
              r["sale_yield_pct"]): r for r in rows}
    assert len(rows) == len(keyed) == 30
    return keyed


def verify():
    original, alt = build(), alternative()
    assert (HERE / "Cases.csv").read_text(encoding="utf-8") == original
    assert (HERE / "TaxSensitivity.csv").read_text(encoding="utf-8") == alt
    a, b = table(original), table(alt)
    lead = table((LEAD / "Cases.csv").read_text(encoding="utf-8"))
    assert a.keys() == b.keys() == lead.keys()
    for key, r in lead.items():
        for col in ("face_ils", "end_usd", "gain_usd"):
            assert a[key][col] == r[col], (key, col)
        assert a[key]["bond_per_100"] == r["price_per_100"], key
        assert b[key]["end_after_offset_usd"] == r["alternative_tax_end_usd"], key
        assert b[key]["gain_after_offset_usd"] == r["alternative_tax_gain_usd"], key
    s = json.loads((LEAD / "Summary.json").read_text(encoding="utf-8"))
    assert s["scenarios"] == len(a) and s["usd_start"] == s["usd_cash_control"] == 40000
    assert s["assumed_coupon_pct"] == 4 and s["coupon_dates_in_first_12_months"] == [12]
    assert s["year1_usd_goal"] == 88000 and s["executable_roundtrips"] == s["confirmed_trades"] == 0
    assert s["year1_end_usd_at_unchanged_fx_by_yield_pct"] == {
        y: float(a[1, 0, 1, y]["end_usd"]) for y in ("3", "4", "5", "6")}
    assert s["year3_end_usd_by_usd_per_ils_change_pct"] == {
        str(f): float(a[1, f, 3, ""]["end_usd"]) for f in (-10, 0, 10)}
    assert s["year1_net_gain_usd_at_unchanged_yield_fx"] == float(a[1, 0, 1, "4"]["gain_usd"])
    assert s["year1_average_usd_per_month_not_distribution"] == round(float(a[1, 0, 1, "4"]["gain_usd"]) / 12, 2)
    assert s["year1_end_usd_doubled_costs_unchanged_yield_fx"] == float(a[2, 0, 1, "4"]["end_usd"])
    assert s["year1_end_usd_6pct_yield_alternative_tax_unchanged_fx"] == float(b[1, 0, 1, "6"]["end_after_offset_usd"])
    for name, fingerprint in s["files_sha256"].items():
        assert sha256((LEAD / name).read_bytes()).hexdigest() == fingerprint, name
    readme = (LEAD / "README.md").read_text(encoding="utf-8")
    results = [x for x in readme.splitlines() if x.startswith("| Year ")]
    assert len(results) == 5
    for y, row in zip(["3", "4", "5", "6", ""], results):
        years = 1 if y else 3
        base = a[1, 0, years, y]
        doubled = a[2, 0, years, y]
        cols = [x.strip() for x in row.strip("|").split("|")]
        def cash(text):
            return float(text.replace("−", "-").replace("$", "").replace(",", ""))
        assert y + "%" in cols[0] if y else "maturity" in cols[0]
        assert [cash(t) for t in cols[1:]] == [
            round(float(base["bond_per_100"]), 2), float(base["end_usd"]),
            float(base["gain_usd"]), float(doubled["gain_usd"])], row
    print("Matched all 30 cases on six numeric fields, key summary numbers, source hashes and all 5 README rows.")


if __name__ == "__main__":
    verify()
