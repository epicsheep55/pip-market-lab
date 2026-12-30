"""Reproduce the offline release with Python 3.12 -B -I -S. Read-only."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def read_code(relative):
    return run_path(str(HERE / relative))


def distinct_keys(items):
    assert len(items) == len(dict(items))
    return dict(items)


def load_report(raw):
    def invalid(value):
        raise ValueError("Nonfinite number " + value)
    return json.loads(raw, object_pairs_hook=distinct_keys, parse_constant=invalid)


def canonical(report):
    return json.dumps(report, allow_nan=False, sort_keys=True, ensure_ascii=True)


def verify():
    if (sys.version_info[:2] != (3, 12) or not sys.flags.no_site or not sys.flags.isolated
            or not sys.dont_write_bytecode or sys.flags.optimize):
        raise ValueError("Use Python 3.12 -B -I -S")
    released = load_report((HERE / "Release.json").read_bytes())
    for path, digest in released.items():
        target = HERE / path
        assert target.resolve().is_relative_to(HERE)
        assert sha256(target.read_bytes()).hexdigest() == digest, path
    run = subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE / "simulate.py")],
                         check=True, capture_output=True, timeout=60)
    assert not run.stderr and len(run.stdout.splitlines()) == 1
    report = load_report(run.stdout)
    assert canonical(report) == canonical(load_report((HERE / "Result.json").read_bytes()))
    assert report["source"]["missing"] == 0 and report["source"]["months"] == 138
    assert report["orders"] == 0 and report["research_only"] is True
    owners = load_report((HERE / "Owners.json").read_bytes())
    assert len(owners) == len(set(item["task"] for item in owners)) == 3
    assert {item["id"] for item in owners} == {"costs", "reversal", "critic"}
    assert all(item["file"] in released for item in owners)
    reader = read_code("reversal/check.py")
    marks = reader["read_marks"]()
    assert reader["fingerprint"](marks) == report["source"]["sequence_sha256"]
    critic = read_code("critic/check.py")["check"]
    checked = critic(report, marks)
    assert checked == 34
    controls = read_code("critic/tests.py")["tests"](critic)
    assert controls == 32
    calendar = read_code("critic/annual.py")["annual"](report, marks)
    assert calendar == [
        dict(year=2019, fee_bps=5, residual_cents=41064, consumed_cents=3958936, gain_cents=841064),
        dict(year=2019, fee_bps=20, residual_cents=25640, consumed_cents=3974360, gain_cents=825640),
    ]
    sequence = read_code("reversal/sequence.py")["run"](marks)
    assert sequence == dict(months=138, no_bill_both_cents=7508499, actual_payments=138,
                            actual_residual_cents=4000179, actual_difference_cents=179,
                            reverse_payments=138, reverse_residual_cents=4141396,
                            reverse_difference_cents=141396, next_payments=138,
                            next_residual_cents=3999984, next_difference_cents=-16)
    interim = read_code("interim.py")["floor_path"]
    floors = [interim(marks, bill) for bill in (0,17780)]
    assert floors == [
        dict(bill_cents=0, first_below="2015-04-30", minimum_cents=3710933,
             worst_date="2015-08-31", ending_cents=7508499),
        dict(bill_cents=17780, first_below="2015-04-30", minimum_cents=3151510,
             worst_date="2023-10-31", ending_cents=4000179),
    ]
    model = read_code("simulate.py")
    for bps, cost in [(5,2602),(20,2605)]:
        assert model["entry"](cost-1,bps) is None
        assert model["entry"](cost,bps)["gross_cents"] == 2500
        assert model["gross_bill"](0,bps) == 0
        for net in [1, 99, 100, 17780, 17781, 400000, 4000000]:
            gross = model["gross_bill"](net,bps)
            assert gross - model["fee"](gross,bps) == net
            assert gross-1-model["fee"](gross-1,bps) < net
    for invalid in (True, 4000000.5, -1):
        try:
            model["entry"](invalid,5)
        except ValueError:
            pass
        else:
            raise AssertionError("Bad amount accepted")
    # Reprice two secondary checks using the original coefficient method rather than
    # the unit ledger. The last bill and liquidation share a single sale.
    prices = [Fraction(v) for _, v in marks]
    terms = model["schedule"](prices, 3997901)
    for record in floors:
        bill = record["bill_cents"]
        gross = model["gross_bill"](bill,5)
        marks_cash = []
        for i, (full, burden) in enumerate(terms, 1):
            terminal = i == len(terms)
            sale = int(full - gross * (burden + int(not terminal)))
            marks_cash.append(model["close"](sale,5) - (bill if terminal else 0))
        assert min(marks_cash) == record["minimum_cents"]
        assert marks[marks_cash.index(min(marks_cash)) + 1][0] == record["worst_date"]
        assert next(marks[i][0] for i,v in enumerate(marks_cash,1) if v < 4000000) == record["first_below"]
        assert marks_cash[-1] == record["ending_cents"]
    for row in report["cases"]:
        if row["eligible_model"]:
            target = row["target"]
            assert target["paid_cents"] == target["paid_months"] * 400000
            assert target["simulated_sales"] == min(row["months"], target["paid_months"]+1)
            assert row["hold"]["simulated_sales"] == 1
    return dict(verified=True, independently_checked=checked, synthetic_controls=controls,
                source_corruptions_rejected=3, historical_months=138,
                year_attribution=calendar, order_test=sequence, interim=floors, orders=0)


if __name__ == "__main__":
    print(json.dumps(verify(), allow_nan=False, sort_keys=True))
