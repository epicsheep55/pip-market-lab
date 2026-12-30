"""Separate integer oracle for eligibility at the session and latency limits."""
from datetime import UTC, datetime, timedelta
from itertools import product
import json
from pathlib import Path
from runpy import run_path


def check():
    here = Path(__file__).resolve().parent
    first = json.loads((here/"First.json").read_bytes())
    classify = run_path(str(here/"isolation.py"))["classify"]
    day = datetime(2026, 12, 30, 14, 30, tzinfo=UTC)

    def stamp(us):
        return (day+timedelta(microseconds=us)).isoformat().replace("+00:00", "Z")

    row = dict(source="eodhd", source_mode="realtime", price_utc=stamp(0),
               received_utc=stamp(0), confirmed_publish_time=True, delay_seconds=0,
               real_account=first["real_account"], approved_public_demo=first["approved_public_demo"],
               symbol="AAPL")
    actual = classify(row, as_of_utc=stamp(0))
    expected = dict(access=first["expected_access"], timing=first["controlled_timing"],
                    exchange_grant=first["exchange_grant"], demo_eligible=first["demo_eligible"])
    if actual != expected or first["naive_eligible"] is not True or actual["demo_eligible"] is not False:
        raise ValueError("first counterexample")

    unit = 1_000_000
    end = 23_400*unit
    trials = 0
    for lag in (0, 900, 1200):
        lo, hi = lag*unit, (lag+120)*unit
        offsets = (lo-1, lo, lo+1, hi-1, hi, hi+1)
        starts = (-1, 0, 1, end-hi-1, end-hi, end-lo-1, end-lo)
        for t, r, a, account, ok in product(starts, offsets, offsets, (True, False), (True, False)):
            sample = dict(row, source_mode="delayed" if lag else "realtime", price_utc=stamp(t),
                          received_utc=stamp(t+r), delay_seconds=lag, real_account=account,
                          approved_public_demo=ok)
            observed = classify(sample, as_of_utc=stamp(t+a))
            allowed = (not account and ok and 0 <= t <= t+r <= t+a < end
                       and lo <= r <= hi and lo <= a <= hi)
            if observed["demo_eligible"] is not allowed or observed["exchange_grant"] is not False:
                raise ValueError("boundary disagreement")
            trials += 1
    return dict(separate_boundary_comparisons=trials, first_verified=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
