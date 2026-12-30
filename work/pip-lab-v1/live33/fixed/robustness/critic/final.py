"""Pinned revision 3. Only the isolated loop's wall reading is frozen."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path


def run():
    root = Path(__file__).resolve().parents[1]
    raw = (root / "v3/data/entry_quotes.py").read_bytes()
    assert sha256(raw).hexdigest() == "bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1"
    source = raw.decode("utf-8-sig")
    h = run_path(str(root / "clock_model.py"))
    checker = run_path(str(root / "critic/challenge.py"))
    checks = checker["check"](h, source)
    assert checks == dict(deadline_ok=[True, False, False], pair_ok=[True, True, False],
                          gap_ms=2100, after_expiry=False, guard_failures=36)
    original = h["Clock"].wall
    readings = []

    def frozen(clock):
        readings.append(round(clock.time() * 1000))
        return 1000.0

    try:
        h["Clock"].wall = frozen
        trials = [checker["probe"](h, source, 6, lag) for lag in (9799, 9800, 9801)]
    finally:
        h["Clock"].wall = original
    elapsed = [case["ms"] for case in trials]
    accepted = [case["complete"] for case in trials]
    assert elapsed == [11999, 12000, 12001] and set(elapsed) <= set(readings)
    assert all(case["target_sent"] == [0, 2100] for case in trials)
    assert accepted == [True, True, False]
    assert trials[-1]["status"] == "exit expired round trip"
    return dict(v3=checks, frozen_ms=elapsed, frozen_ok=accepted)
