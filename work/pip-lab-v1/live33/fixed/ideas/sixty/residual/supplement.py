"""Extend the sealed synthetic held-row witness with the two required nulls."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
AUDIT = "21a08f4e9807f2d37d317b8d6691fbad7eeaf2d7f53704bffb4b1f9bb739c860"
WITNESS = "6ee55f066d6625b0e0c2fec5d6ba4ae3dab79a6ac3d1b7ea455a184f7ca17950"


def check():
    if not __debug__:
        raise RuntimeError("Run without optimization")
    source = HERE.parent / "lead/audit.py"
    raw = (HERE / "Witness.json").read_bytes()
    assert sha256(source.read_bytes()).hexdigest() == AUDIT and sha256(raw).hexdigest() == WITNESS
    audit = run_path(str(source))["audit"]
    witness = json.loads(raw)
    histories = witness["hidden_difference_and_original_raw"]
    assert witness["synthetic"] is True and len(histories) == 8
    assert {v[1] for v in histories.values()} == {400000, 600000, 750000}
    cycle, d = witness["same_published_row"]
    observations = dict(cycles=[cycle] + [dict(position=i, rows=[]) for i in range(2,13)])
    registration = dict(scheduled=["Order"] * 12)
    assert "method" not in d and "bps" not in d
    try:
        audit(observations, dict(diagnostics=[d]), registration)
    except ValueError as err:
        assert str(err) == "required fields"
    else:
        raise AssertionError("Incomplete original schema accepted")
    # All eight alternative histories had byte-identical published rows. Adding
    # the same constants and empty remaining positions preserves that equality.
    detail = dict(diagnostics=[dict(d, method=None, bps=None)])
    out = audit(observations, detail, registration)
    assert out["schedule_checked"] and out["sizing_reconciled"] and not out["unknown_positions"]
    assert out["assigned"] == out["unresolved_slots"] == 0
    item, = out["items"]
    assert item["first"] and item["status"] == "held" and item["reason"] == "common_preflight"
    assert (item["nominal"], item["amount_raw"], item["reference_raw"]) == ("native_60", 600000, 750000)
    return dict(synthetic=True, audit=AUDIT, witness=WITNESS, ambiguous_histories=len(histories),
                omitted_fields_rejected=True, method=None, bps=None, schedule_checked=out["schedule_checked"],
                sizing_reconciled=out["sizing_reconciled"], status=item["status"], assigned=out["assigned"])


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
