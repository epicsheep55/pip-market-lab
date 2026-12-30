"""Challenge the supplemental read deadline with a fixed wall/monotonic clock pair."""
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


def run():
    old = run_path(str(HERE / "expiry.py"))["run"]()
    assert old["first_candidate_fresh"] == old["other_candidate_fresh"] == [True, False, False]
    gate = run_path(str(HERE.parent / "recovery.py"))["Gate"]
    begin = run_path(str(HERE.parent / "reserve.py"))["begin"]
    now, start = 1_800_000_000, 200.

    def inspect(stamps, after=4., scan_left=35., wall=now):
        cohort = begin(gate(), (0, 1), stamps, wall, start, start + scan_left)
        cohort.record(0, "ConnectTimeout")
        cohort.record(1, "OK")
        remaining = cohort.claim(0, start + after, 0.)
        deadline = cohort.deadline - start
        cohort.finish()
        return [deadline, remaining]

    def pair(age, sibling, **kwargs):
        return inspect({0: now - age, 1: now - sibling}, **kwargs)

    checks = {
        "original_107_25": pair(107.25, 107),
        "older_sibling": pair(2, 107.25),
        "stale_sibling": pair(2, 121),
        "age_120": pair(120, 2),
        "age_106": pair(106, 2),
        "age_106_after_wait": pair(106, 2, after=4.75),
        "age_107_equality": pair(107, 2),
        "age_106_875": pair(106.875, 2),
        "host_deadline": pair(2, 2, after=5),
        "scan_13": pair(0, 0, scan_left=13),
        "scan_13_125": pair(0, 0, scan_left=13.125),
        "scan_9": pair(0, 0, scan_left=9),
        "scan_elapsed": pair(0, 0, scan_left=-1),
        "later_screen_exposure": pair(93.75, 1, after=4.75),
    }
    assert checks["original_107_25"] == checks["older_sibling"] == [3.75, 0]
    assert checks["age_120"] == checks["stale_sibling"] == [0, 0]
    assert checks["age_106"] == [5, 1] and checks["age_106_after_wait"] == [5, .25]
    assert checks["age_107_equality"] == checks["scan_13"] == [4, 0]
    assert checks["age_106_875"] == checks["scan_13_125"] == [4.125, .125]
    assert checks["host_deadline"] == [5, 0]
    assert checks["scan_9"] == checks["scan_elapsed"] == [0, 0]
    assert checks["later_screen_exposure"] == [5, .25] and old["later_screen_fresh"] == [True, False, False]
    malformed = [None, {}, {0: now}, {1: now}, {0: now, 1: now, 2: now}, {False: now, 1: now}]
    malformed.extend({0: now, 1: bad} for bad in (
        now + .125, float("inf"), float("nan"), None, True, -1, 0, str(now)))
    for stamps in malformed:
        assert inspect(stamps) == [0, 0]
    assert pair(0, 0, wall=float("nan")) == [0, 0]
    assert pair(0, 0, scan_left=float("inf")) == [0, 0]
    return {"deadline_and_remaining_seconds": checks,
            "invalid_inputs_refused": len(malformed)+2,
            "wait_after_4s_prevented_at_age_107_25": True,
            "downstream_screen_still_needs_freshness": True}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
