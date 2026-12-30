"""Verify all D1 lead output fields against frozen independent figures and cohort identities."""
import csv
import json
from decimal import Decimal, ROUND_HALF_EVEN
from fractions import Fraction
from pathlib import Path

import rebuild as alt


HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
KEYS = {
    "Ledger.csv": ("channel", "dollars", "case", "month"),
    "Periods.csv": ("channel", "dollars", "case", "first", "last"),
    "Hurdles.csv": ("channel", "months", "dollars"),
}


def load(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert len(set(reader.fieldnames)) == len(reader.fieldnames)
        rows = list(reader)
        assert all(None not in r and None not in r.values() for r in rows)
        return rows


def monthly(model, m):
    # Previous cohorts have already paid. Include all labour through month m before collecting.
    end = model.cutoff(m)
    start = model.cutoff(m - 1) if m else {k: 0 for k in end}
    row = {key: val - start[key] for key, val in end.items()}
    for key in ("pending_units", "pending_cents"):
        row[key] = end[key]
    before = start["receipts_cents"] - end["outlay_cents"]
    return dict(**model.key, month=m, **row, owner_balance_cents=end["owner_cents"],
                surplus_balance_cents=end["surplus_cents"], owner_before_cents=before,
                surplus_before_cents=before - end["hours"] * alt.HOURLY_CENTS)


def to_usd(exact_cents):
    val = Fraction(exact_cents) / 100
    return (Decimal(val.numerator) / Decimal(val.denominator)).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_EVEN)


def expected_rows():
    models = {(c.name, str(d), s): alt.Model(c, d, s)
              for c in alt.CHANNELS for d in c.prices for s in alt.SCENARIOS}
    months = [monthly(model, m) for model in models.values() for m in range(17)]
    spans = load(HERE / "Periods.csv")
    for row in spans:
        model = models[row["channel"], row["dollars"], row["case"]]
        # Independent outside_cents is within the named interval. Lead funding runs from inception.
        local_need = int(row.pop("outside_cents"))
        for stem in ("owner", "surplus"):
            row[stem + "_average_usd"] = to_usd(row.pop(stem + "_average_cents"))
            lifetime_need = max(0, max(-monthly(model, t)[stem + "_before_cents"]
                                      for t in range(int(row["last"]) + 1)))
            row[stem + "_funding_to_end_cents"] = lifetime_need
            if stem == "owner" and row["first"] == "1":
                assert lifetime_need == local_need
    hurdles = load(HERE / "Hurdles.csv")
    for row in hurdles:
        for extra in ("slope_cents", "algebraic_wins", "within_attempts"):
            row.pop(extra)
    return {"Ledger.csv": months, "Periods.csv": spans, "Hurdles.csv": hurdles}


def keyed(rows, keys):
    lookup = {tuple(str(row[k]) for k in keys): row for row in rows}
    assert len(lookup) == len(rows), "Duplicate row"
    return lookup


def compare(name, expected, actual):
    keys = KEYS[name]
    left, right = keyed(expected, keys), keyed(actual, keys)
    assert set(left) == set(right), (name, "Row keys differ", set(left) ^ set(right))
    numeric, blanks = 0, 0
    for key, independent in left.items():
        lead = right[key]
        assert set(lead) == set(independent), (name, "Columns differ", key)
        for field, value in independent.items():
            if field in keys:
                continue
            if value == "":
                assert lead[field] == "", (name, "Expected unavailable", key, field)
                blanks += 1
            else:
                assert Decimal(str(value)) == Decimal(lead[field]), (name, key, field, value, lead[field])
                numeric += 1
    return dict(unique_rows=len(left), numeric_nonkey_values=numeric, unavailable_values=blanks)


def negative_controls(expected, actual):
    caught = []
    def must_reject(tag, filename, rows):
        try:
            compare(filename, expected[filename], rows)
        except AssertionError:
            caught.append(tag)
            return
        raise AssertionError("Missed " + tag)
    ledger = actual["Ledger.csv"]
    must_reject("missing month", "Ledger.csv", ledger[1:])
    must_reject("duplicate month", "Ledger.csv", ledger + ledger[:1])
    for label, table, i, col, value in [
        ("settle first cohort early", "Ledger.csv", 1, "settled_units", "4"),
        ("waive failed proposal time", "Ledger.csv", 1, "failed_minutes", "0"),
        ("include setup twice", "Periods.csv", 0, "hours", "480"),
        ("treat cash as economic surplus", "Periods.csv", 0, "surplus_cents",
         actual["Periods.csv"][0]["owner_cents"]),
        ("round one cent too low", "Hurdles.csv", 0, "required_price_cents", "176020"),
        ("claim unavailable win count", "Hurdles.csv", 0, "selected_wins", "20"),
    ]:
        records = actual[table].copy()
        records[i] = {**records[i], col: value}
        must_reject(label, table, records)
    return caught


def main():
    assert __debug__, "Checks require Python without -O"
    ours = json.loads((HERE / "Receipt.json").read_text(encoding="utf-8"))
    theirs = json.loads((LEAD / "Receipt.json").read_text(encoding="utf-8"))
    assert ours["input_sha256"] == alt.LOCK and ours["program_sha256"] == alt.sha(HERE / "rebuild.py")
    for name, data in ours["results"].items():
        assert data["sha256"] == alt.sha(HERE / name)
        assert data["rows"] == len(load(HERE / name))
    assert set(theirs["sha256"]) == {"Protocol.md", "Scoring.md", "model.py", *KEYS}
    for name, digest in theirs["sha256"].items():
        assert digest == alt.sha(LEAD / name)
        if name in alt.LOCK:
            assert digest == alt.LOCK[name]
    expected = expected_rows()
    actual = {name: load(LEAD / name) for name in KEYS}
    counts = {name: compare(name, expected[name], actual[name]) for name in KEYS}
    probes = negative_controls(expected, actual)
    periods = expected["Periods.csv"]
    yr1 = [row for row in periods if row["last"] == "12"]
    assert theirs["cases"] == len(yr1) == 54
    assert theirs["year1_target_hits"] == sum(int(r["surplus_average_pass"]) for r in yr1)
    assert theirs["months_above_capacity"] == sum(r["overloads"] for r in expected["Ledger.csv"])
    assert theirs["measured_payments"] == 0 and theirs["observed_conversions"] is None
    out = {
        "study": "PIP-278 D1 comparison, 29 December 2026 UTC",
        "comparison_sha256": alt.sha(Path(__file__)),
        "lead_receipt_sha256": alt.sha(LEAD / "Receipt.json"),
        "independent_receipt_sha256": alt.sha(HERE / "Receipt.json"),
        "lead_hashes_matched": len(theirs["sha256"]),
        "independent_hashes_matched": len(alt.LOCK) + 1 + len(ours["results"]),
        "checks": counts, "mismatches": 0, "negative_controls_rejected": probes,
        "year1_cash_passes": sum(int(r["owner_average_pass"]) for r in yr1),
        "year1_economic_passes": sum(int(r["surplus_average_pass"]) for r in yr1),
        "month16_economic_passes": sum(int(r["surplus_average_pass"]) for r in periods
                                       if r["first"] == "1" and r["last"] == "16"),
        "observed_receipts_verified": 0,
    }
    (HERE / "Comparison.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
