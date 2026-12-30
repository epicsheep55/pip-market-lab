"""Challenge the isolated release timing harness with an entry-side synchronous delay."""
from pathlib import Path
from runpy import run_path


def entry_case(h, source, extra_ms, leg_ms=3320):
    # This instance of the harness belongs only to this call. Change the
    # synthetic measurement callback, leaving the excerpt and timers intact.
    test = h["run_case"]
    namespace = test.__globals__
    original = namespace["source_calls"]

    def with_delay(text, env):
        preview = env["route_preview"]
        original_check = preview.measure
        clock = env["time"].monotonic.__self__

        def measure(data, point, c, src, dst, raw, *, usdc):
            answer = original_check(data, point, c, src, dst, raw, usdc=usdc)
            if c.mint == "three" and src == "test quote":
                clock.elapsed = round(clock.elapsed + extra_ms / 1000, 9)
            return answer

        preview.measure = measure
        return original(text, env)

    namespace["source_calls"] = with_delay
    try:
        return test(source, leg_ms)
    finally:
        namespace["source_calls"] = original


def run():
    h = run_path(str(Path(__file__).resolve().parents[1] / "clock_model.py"))
    original = h["source_text"]()
    corrected = h["variant"](original)
    case = h["run_case"]
    tails = [79, 80, 81, 100]
    before = [case(original, 3320, tail=t) for t in tails]
    after = [case(corrected, 3320, tail=t) for t in tails]
    for t, old, new in zip(tails, before, after, strict=True):
        assert old["elapsed_ms"] == new["elapsed_ms"] == 19920 + t
        assert old["dispatch"] == new["dispatch"] and len(old["dispatch"]) == 6
        assert old["complete"] == 3 and new["complete"] == (3 if t < 80 else 2)
        assert new["statuses"][-1] == ("verified" if t < 80 else "exit quote timed out")
    controls = []
    for cool in (False, True):
        old = case(original, 3320, refuse=1, cool=cool)
        new = case(corrected, 3320, refuse=1, cool=cool)
        assert old == new
        assert ["one", "exit"] not in [s[:2] for s in new["dispatch"]]
        assert len(new["dispatch"]) == (1 if cool else 5)
        assert new["complete"] == (0 if cool else 2)
        assert new["statuses"][0] == ("entry rate limited" if cool else "entry no public Jupiter quote (HTTP 400)")
        controls.append(new["complete"])
    target = '        data = await _request(client, "GET", endpoint, ttl=8, auth=None,'
    assert corrected.count(target) == 1
    proposal = corrected.replace(target, "        if time.monotonic() >= deadline:\n            raise TimeoutError\n" + target)
    for t, expected in zip(tails, after, strict=True):
        assert case(proposal, 3320, tail=t) == expected
    for cool in (False, True):
        assert case(proposal, 3320, refuse=1, cool=cool) == case(original, 3320, refuse=1, cool=cool)
    dispatch = {}
    for ms, delay in ((3320, 3400), (3980, 100)):
        for label, candidate in (("end", corrected), ("both", proposal)):
            edge = [entry_case(h, candidate, delay + delta, ms) for delta in (-1, 0, 1)]
            assert all(r["complete"] == 2 and r["statuses"][-1] == "exit quote timed out" for r in edge)
            attempts = [r["dispatch"][-1][2] if len(r["dispatch"]) == 6 else None for r in edge]
            assert attempts == ([19999, 20000, 20001] if label == "end" else [19999, None, None])
            dispatch[label + "_" + str(ms)] = attempts
    return {"before": [r["complete"] for r in before], "after": [r["complete"] for r in after],
            "refusal_complete": controls, "exit_dispatch_ms": dispatch}
