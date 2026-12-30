"""Check the shared inert Build fixture against independent integer millisecond limits."""
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


def check():
    oracle = run_path(str(HERE / "audit.py"))
    shared = run_path(str(HERE.parent / "fixture.py"))
    run = shared["run"]
    timing = oracle["boundaries"]()
    verified = "verified"
    expired = "exit expired round trip"
    missed = "exit expired market evidence"
    invalid = "entry unverified route preview market"

    def verify(inputs, starts, finish, reason):
        result = run(**inputs)
        assert result["synthetic"] and result["decoder_stub"] and not result["authority"]
        assert result["reason"] == reason and result["full"] is (reason == verified)
        assert result["sent"] == [(1_000_000 + s) / 1000 for s in starts]
        assert result["finished"] == (1_000_000 + finish) / 1000
        assert result["observed_inputs"] == [500000, 496250][:len(starts)]
        # Measurements are diagnostics. The fixture checks that failed results
        # actually cleared prior and current candidate timestamps and quantities.
        assert (result["entry"] is not None) == bool(starts)
        assert (result["exit"] is not None) == (len(starts) == 2)
        if result["exit"] is not None:
            assert result["entry"]["minimum"] == result["exit"]["input"] == 496250

    for (latency, decode), (sale, finish, ok) in zip(oracle["TIMES"], timing, strict=True):
        assert all(0 < ms < 4000 for ms in latency)
        inputs = dict(latency=tuple(n / 1000 for n in latency), decode=tuple(n / 1000 for n in decode))
        verify(inputs, [0, sale], finish, verified if ok else expired)

    # A 90s migration window must survive both dispatches and the last measurement.
    ages = [
        (-1, 0, invalid), (0, 2, verified), (87799, 2, verified), (87800, 2, verified),
        (87801, 2, missed), (87900, 2, missed), (87901, 1, missed),
        (90000, 1, missed), (90001, 0, invalid),
    ]
    for age, count, reason in ages:
        verify(dict(age=age / 1000), [0, 2100][:count], (0, 2100, 2200)[count], reason)
        assert (count == 2) == (0 <= age <= 90000 - 2100)
        assert (reason == verified) == (0 <= age <= 90000 - 2200)
    # Completion at both limits passes. Crossing both reports the chain timeout first.
    for age, decode, reason in ((78, 4500, verified), (78.001, 4500, missed), (78, 4501, expired)):
        verify(dict(age=age, latency=(3.75, 3.75), decode=(0, decode/1000)),
               [0, 3750], 7500 + decode, reason)
    # An expired proof cannot be refreshed merely by spending more time on a quote.
    assert all(87801 + 2200 + more > 90000 for more in (0, 1, 2100, 4500))
    return dict(timing_cases=len(timing), migration_cases=len(ages), combined_cases=3,
                max_start_age_ms_at_2200=87800, at_87801="both measured but held",
                at_87901="entry measured, no sale", at_90001="neither requested",
                fallback_attempts=0, real_requests=0, decoder_stub=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
