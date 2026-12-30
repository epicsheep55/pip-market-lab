"""Recheck the original frozen report, then the separate zero-fee/par challenge."""
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent
PINS = {
    "verify.py": "0f962f70dec7160a723886ba0b950f5a31c3061f5987905e748ec5ea8d27c3dd",
    "Frozen.json": "3d0b30b6af332e5099e1d77891f651e151f1b1aae4ab71ae0077850e2e161769",
    "Results.json": "ba431b472b44306dffd98bbc27dba55a13760e485caa8e7bc9f95144916ac395",
    "Boundaries.md": "58a7aac0e916fce4dee6e7819e896c0bfdd2ec9641a8dde9e043dfd1e3b6cd25",
    "critic/par.py": "09d04a5378bf175c63c6c7ca5a130928e44974a05a0667fb16949a38a7133bb7",
}


def validate():
    assert {k:sha256((ROOT/k).read_bytes()).hexdigest() for k in PINS} == PINS
    core = run_path(str(ROOT/"verify.py"), run_name="__main__")
    report = core["report"]
    rows = report["rows"]
    denied = [r for r in rows if not r["at9700"] and r["entry"] == 50_000]
    assert len(denied) == 8 and all(r["bridge"] and r["tier_bps"] < 1000 for r in denied)
    assert all(r["no_bridge_margin"] > 0 for r in denied)
    # Independent decimal search against the sum of the two single-factor effects.
    combined = run_path(str(ROOT/"critic/par.py"))["check"]()
    def best(r):
        return r["no_fee_margin"] + (r["par_margin"]-r["margin"])
    closest = max(denied,key=best)
    assert max(map(best,denied)) < 0
    assert combined["originally_blocked_still_blocked_at_par_zero_fees"] == len(denied)
    assert best(closest) == F(combined["closest_signed_margin_microdollars"])
    assert all(closest[k] == combined["closest_"+k] for k in (*core["KEYS"],"principal"))
    fee_diffs = sorted({a["recover"]-b["recover"] for a,b in zip(rows[::2],rows[1::2])})
    setup_diffs = sorted({rows[i+2]["recover"]-r["recover"] for i,r in enumerate(rows) if not r["bridge"]})
    example = next(c for c,_ in core["cases"]() if c["capital_cents"] == 800 and c["tier_bps"] == 1000
                   and c["size"] == 170 and c["bridge"] and c["entry"] == 50_000)
    at = run_path(str(ROOT/"impulse/resize.py"))["at"]
    boundary = [at(example,t) for t in (59_455_728,59_455_729)]
    assert boundary == [706_546,706_545]
    paid = lambda extra: example["principal"] + (example["entry"]+example["rent"]+extra)*example["sol"]/1000
    assert paid(2) <= example["cap"] < paid(3)
    return {"post_freeze_disproof":combined,"inputs":PINS,"entry_fee_differences_micro_USDC":fee_diffs,
            "bridge_differences_micro_USDC":setup_diffs,"example_quantities_at_adjacent_SOL_ticks":boundary,
            "example_extra_lamports_under_paid_cap":2,"hypothetical":True,"verified_trades":0}


if __name__ == "__main__":
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2] == (3,12) and sys.argv[1:] in ([],["save"])):
        raise SystemExit("Use Python 3.12 -B -I -S confirm.py [save]")
    save = bool(sys.argv[1:])
    sys.argv[1:] = []
    data = (json.dumps(validate(),sort_keys=True,indent=2)+"\n").encode("ascii")
    output = ROOT/"Disproof.json"
    if save:
        with output.open("xb") as f:
            f.write(data)
    assert output.read_bytes() == data
    print("Disproof",sha256(data).hexdigest())
