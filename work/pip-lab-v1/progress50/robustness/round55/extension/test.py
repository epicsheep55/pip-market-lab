"""Exercise support rules without inventing new prices or purchases."""
from pathlib import Path
import json
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
key = ("full", "kucoin", "0")


def example(a, b, reuse=None):
    when, coin = "2026-10-03T06:00Z", "ZEC"
    pair, available = {}, {}
    for lag, status in enumerate((a, b), 1):
        pair[lag] = dict(reviews=[dict(decision=when, symbol=coin, status=status)])
        if status in m["KNOWN"]:
            available["kucoin", "0", when, coin, lag] = (status, ())
    if reuse is not None:
        available["kucoin", "0", when, coin, 2] = (reuse, ())
    return m["inventory"](key, pair, available)


def run():
    assert example("close", "busy")["close_reuse"] == 1
    assert example("busy", "open")["two_only"] == 1
    assert example("bought", "busy")["single_timing_gaps"][0]["missing_lag"] == 2
    assert example("busy", "busy")["neither_known"] == 1
    assert example("late", "late")["two_unsupported"] == 0
    assert example("bought", "busy", "open")["cross_start_reuse"] == 1
    assert example("open", "bought")["both_known"] == 1
    try:
        example("close", "bought")
    except ValueError:
        pass
    else:
        raise AssertionError("accepted conflicting prior-close records")
    cases = m["archive"]()
    result = m["analyze"](cases)
    json.dumps(result, allow_nan=False)
    for (window, feed, fee), pair in cases.items():
        report = result["|".join((window, feed, fee))]
        funded = [{s["decision"] for s in pair[lag]["sales"]} for lag in (1, 2)]
        assert report["jointly_paid"] == len(funded[0] & funded[1])
        assert report["reviews"] == (1948 if window == "full" else 488)
        assert report["one_only"] == int((window, feed) == ("full", "binance"))
        assert report["two_only"] == 0 and report["neither_known"] == report["both_busy"]
    print("Eight synthetic cases and eight paired archive calendars verified")


if __name__ == "__main__":
    run()
