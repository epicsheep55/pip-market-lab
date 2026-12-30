"""Synthetic contrasts. All clocks and rights assertions here are invented."""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from itertools import product
import json
from pathlib import Path
from runpy import run_path


def check():
    classify = run_path(str(Path(__file__).with_name("isolation.py")))["classify"]
    origin = datetime(2026, 12, 30, 14, 30, tzinfo=UTC)
    second = 1_000_000
    end = 23_400 * second

    def stamp(us):
        return (origin + timedelta(microseconds=us)).isoformat().replace("+00:00", "Z")

    base = dict(source="eodhd", source_mode="realtime", price_utc=stamp(0),
                received_utc=stamp(second), confirmed_publish_time=True,
                delay_seconds=0, real_account=False, approved_public_demo=True, symbol="AAPL")
    counts = Counter()
    public = "approved_public_demo"

    def test(row, timing, *, access=public, asof=stamp(second), freshness=120):
        saved = deepcopy(row)
        actual = classify(row, as_of_utc=asof, freshness_seconds=freshness)
        expected = dict(access=access, timing=timing, exchange_grant=False,
                        demo_eligible=access == public and timing in ("current", "delayed"))
        if actual != expected or row != saved or any(type(actual[k]) is not type(v) for k, v in expected.items()):
            raise AssertionError((counts.total(), expected, actual))
        counts[timing] += 1
        if actual["demo_eligible"]:
            counts["eligible"] += 1

    # Identical clock evidence and all four combinations of access declarations.
    for source, symbol, lag, account, approved in product(
            ("eodhd", "twelve_data"), ("AAPL", "NVDA", "MSFT"),
            (0, 900, 1200), (False, True), (False, True)):
        received = stamp(lag*second)
        row = dict(base, source=source, symbol=symbol, real_account=account,
                   approved_public_demo=approved, delay_seconds=lag,
                   source_mode="delayed" if lag else "realtime", received_utc=received)
        tier = "account_required" if account else public if approved else "incidental_demo"
        test(row, "delayed" if lag else "current", access=tier, asof=received)

    # Recheck a previously timely receipt without changing it. A one-microsecond
    # drift across the expiry must remove eligibility even if the sample is cached.
    for lag in (0, 900, 1200):
        lo, hi = lag*second, (lag+120)*second
        row = dict(base, delay_seconds=lag, source_mode="delayed" if lag else "realtime",
                   price_utc=stamp(second), received_utc=stamp(second+lo))
        good = "delayed" if lag else "current"
        test(row, good, asof=stamp(second+hi))
        test(row, "stale_sample", asof=stamp(second+hi+1))
        test(row, "unverified", asof=stamp(second+lo-1))
        test(dict(row, received_utc=stamp(second+lo-1)), "unverified", asof=stamp(second+hi))
        test(dict(row, received_utc=stamp(second+hi)), good, asof=stamp(second+hi))
        test(dict(row, received_utc=stamp(second+hi+1)), "stale_sample", asof=stamp(second+hi+1))
        test(dict(row, price_utc=stamp(-1)), "stale_sample", asof=stamp(second+lo))
        test(dict(row, received_utc=stamp(end-1), price_utc=stamp(end-1-lo)), good, asof=stamp(end-1))
        test(dict(row, received_utc=stamp(end-1), price_utc=stamp(end-1-lo)), "unverified", asof=stamp(end))
        test(dict(row, confirmed_publish_time=False), "unverified", asof=stamp(second+lo))

    old = "2026-11-27T20:00:00Z"
    for mode in ("demo", "unknown"):
        test(dict(base, source_mode=mode), "unverified")
        test(dict(base, source_mode=mode, price_utc=old), "stale_sample")
    test(dict(base, price_utc=old), "stale_sample")
    close = dict(base, source_mode="previous_close", price_utc="2026-12-29T21:00:00Z",
                 delay_seconds=None, confirmed_publish_time=False)
    test(close, "previous_close")
    test(dict(close, price_utc=None), "previous_close")
    test(dict(close, price_utc=stamp(0)), "unverified")
    test(dict(close, delay_seconds=900), "unverified")
    test(dict(base, price_utc=stamp(second+1)), "unverified")
    test(dict(base, received_utc=stamp(-1)), "unverified")
    test(base, "stale_sample", freshness=0)
    for bad in (None, -1, True, 121, 120.0):
        test(base, "unverified", access="unsupported", freshness=bad)
    for bad in (None, "", "2026-12-30T14:30:00", "2026-12-30T14:30:00.0000001Z",
                "2026-12-30T14:30:60Z", "2026-12-30T09:30:00-05:00", 1, []):
        test(base, "unverified", asof=bad)
        test(dict(base, price_utc=bad), "unverified")
        test(dict(base, received_utc=bad), "unverified")
    for key in base:
        test({k: v for k, v in base.items() if k != key}, "unverified", access="unsupported")
    for row in (None, [], dict(base, extra=False), dict(base, symbol="AAPL.US"),
                dict(base, source="EODHD"), dict(base, source_mode="exchange"),
                dict(base, real_account=0), dict(base, approved_public_demo=1)):
        test(row, "unverified", access="unsupported")
    for bad in (None, True, False, 1, "yes"):
        if bad is not True:
            test(dict(base, confirmed_publish_time=bad), "unverified")
        test(dict(base, delay_seconds=bad), "unverified")
    for bad in (0, 899, 901, 1199, 1201, "900", 900.0, True):
        test(dict(base, source_mode="delayed", delay_seconds=bad,
                  received_utc=stamp(900*second)), "unverified", asof=stamp(900*second))
    eligible = counts.pop("eligible")
    return dict(synthetic_records=counts.total(), timing=dict(counts), demo_eligible=eligible,
                exchange_grants=0, market_observations=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
