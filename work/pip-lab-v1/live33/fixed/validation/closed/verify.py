"""PIP491. Verify the closed time study without loading the application."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
CHECKS=("audit.py","overlap/verify.py","critic/verify.py")


def compute():
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise ValueError("Python 3.12 with assertions required")
    tests={name:runpy.run_path(str(HERE/name))["verify"]() for name in CHECKS}
    actual=tests["audit.py"]["observed"]
    timing=tests["overlap/verify.py"]["calendar"]
    pause=tests["critic/verify.py"]
    assert timing["known_partial_screens"]==actual["sources"]["partial"]==12
    assert sum(actual["decisions"].values())==pause["reviewed"]==36
    assert actual["decisions"]["assigned"]==pause["unchanged_entry_refusals"]==5
    assert actual["actual_interrupted_positions"]==pause["complete_pairs"]==0
    assert actual["clocked_pricing_phases"]==len(pause["waited_by_position_and_last_gap_ms"])==4
    for position,delta in pause["waited_by_position_and_last_gap_ms"]:
        phase=actual["phases"][str(position)]
        assert phase["through_review_ns"]-phase["through_last_refusal_ns"]==delta*1_000_000
        assert phase["screen_to_review_us"]==timing["screen_to_review_us"][position-1]
    assert timing["grid_offsets_us"][0]+sum(timing["screen_to_review_us"])+sum(
        timing["review_to_next_us"])==timing["start_to_review_us"]
    assert timing["start_to_review_us"]+timing["remaining_at_review_us"]==1_800_000_000
    assert actual["last_screen_to_cutoff_us"]-timing["screen_to_review_us"][-1]==timing["remaining_at_review_us"]
    digest={name:sha256((HERE/name).read_bytes()).hexdigest() for name in CHECKS}
    return dict(evidence=tests,verifier_sha256=digest)


def verify():
    prior=json.loads((HERE/"Result.json").read_bytes())
    if compute()!=prior:
        raise ValueError("Study inputs or conclusions changed")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [r["id"] for r in owners]==["validation","overlap","critic"]
    assert all(r["task"] and (HERE/r["file"]).is_file() for r in owners)
    return dict(positions=12,screened_rows=36,assigned=5,priced_phases=4,
                pre_review_refusals=5,interrupted_positions=0,complete_pairs=0)


if __name__=="__main__":
    print(verify())
