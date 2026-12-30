"""Independently challenge the draft timestamp check using synthetic raw headers."""
from email.utils import formatdate
from pathlib import Path
from runpy import run_path
import json


HERE = Path(__file__).resolve().parent


def run():
    stamp = run_path(str(HERE.parent / "recovery.py"))["verified_stamp"]
    previous = run_path(str(HERE / "freshness.py"))["run"]()["second_response"]
    now = 1_800_000_000

    def date(offset=0):
        return formatdate(now + offset, usegmt=True)

    # Expected ages are independently specified, including parser failures with fresh headers.
    cases = {
        "missing_date_age": ([], [], None),
        "age_only": ([], ["60"], None),
        "date_only": ([date(-95)], [], 95),
        "fresh_date_and_age": ([date()], ["0"], 0),
        "future_60s": ([date(60)], ["0"], None),
        "future_61s": ([date(61)], ["0"], None),
        "cache_600s": ([date(-45)], ["600"], 600),
        "cache_601s": ([date(-45)], ["601"], None),
        "date_601s": ([date(-601)], ["1"], None),
        "date_older_than_age": ([date(-210)], ["120"], 210),
        "age_older_than_date": ([date(-20)], ["120"], 120),
        "empty_body": ([date()], ["0"], 0),
        "other_mint": ([date()], ["0"], 0),
    }
    assert set(cases) == set(previous)
    accepted, stricter, blocked_body = [], [], []
    for label, (dates, ages, expected) in cases.items():
        result = stamp(dates, ages, now)
        assert result == (None if expected is None else now - expected), label
        if previous[label]["status"] != "OK":
            if result is not None:
                blocked_body.append(label)
        elif result is None:
            stricter.append(label)
        else:
            assert result <= now - previous[label]["age_s"]
            accepted.append(label)
    assert stricter == ["missing_date_age", "age_only", "future_60s"]
    assert blocked_body == ["empty_body", "other_mint"] and len(accepted) == 5

    invalid_dates = [[], [date(), date()], [date(-90), date()], [date(1)], [date(-601)],
                     [date().replace("Fri,", "Mon,")], [date().replace("GMT", "UTC")],
                     ["invalid"], [""], [None], [date() + " "]]
    invalid_ages = [["1", "2"], ["0", "0"], ["+1"], ["-0"], ["-1"], ["1.0"], ["0e0"],
                    [" 1"], ["1 "], ["1, 2"], ["١"], ["601"], ["00000000000000000"],
                    ["NaN"], [""], [None], [1], [True]]
    assert all(stamp(x, [], now) is None for x in invalid_dates)
    assert all(stamp([date()], x, now) is None for x in invalid_ages)
    assert stamp([date(-600)], [], now) == now - 600
    assert stamp([date(-600)], [], now + .01) is None
    assert stamp([date(-300)], ["0000000000000600"], now) == now - 600
    assert stamp([date(-300)], ["100"], now) == now - 300

    # Delay after receipt can advance now - Age. Preserve the receipt stamp as an upper bound.
    receipt = stamp([date()], ["600"], now)
    later = stamp([date()], ["600"], now + 1)
    assert later == receipt + 1 and now + 1 - min(receipt, later) == 601

    malformed = [(None, []), ([date()], None), ([date()], "4"), ([date()], ""),
                 ([date()], {}), ({1: date()}, [])]
    exceptions, admitted = 0, 0
    for dates, ages in malformed:
        try:
            admitted += int(stamp(dates, ages, now) is not None)
        except (TypeError, KeyError, IndexError):
            exceptions += 1
    assert exceptions == admitted == 0, "Invalid raw header containers must return None"
    return dict(synthetic_responses=len(cases), retained=accepted, now_rejected=stricter,
                fresh_headers_invalid_body=blocked_body, rejected_date_lists=len(invalid_dates),
                rejected_age_lists=len(invalid_ages), boundary_checks=4, delayed_age_at_original_stamp=601,
                malformed_container_checks=len(malformed), container_errors=exceptions, container_admitted=admitted)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
