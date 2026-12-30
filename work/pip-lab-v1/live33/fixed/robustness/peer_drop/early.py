"""Replay the pinned v3 reference path using only the lab's virtual clock."""
import asyncio
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import FunctionType, SimpleNamespace


BASE = Path(__file__).resolve().parents[1]
PIN = "bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1"


def us(t):
    return round(t * 1_000_000)


def _case(harness, text, prior, wakes):
    wakeups, guard_due, dispatch = [], [], []
    state = {}

    def extract(source, env):
        # Only the timing excerpt sees this facade. Service sleeps and timeout
        # cancellation keep the unmodified virtual loop supplied by run_case.
        clock = env["time"].monotonic
        request = env["_request"]
        state.update(clock=clock, queue=env["_PACING"])

        async def pacing_wait(delay):
            intended = clock() + delay
            early = len(wakeups) < wakes
            remaining = max(0, us(delay) - 1000) if early else None
            await asyncio.sleep(remaining / 1_000_000 if early else delay)
            wakeups.append([us(intended), us(clock())])

        async def traced_request(*args, **kwargs):
            dispatch.append(us(clock()))
            return await request(*args, **kwargs)

        env["asyncio"] = SimpleNamespace(sleep=pacing_wait, Lock=asyncio.Lock,
                                         timeout=asyncio.timeout)
        env["_request"] = traced_request
        return harness["source_calls"](source, env)

    def fixture(name, loop):
        def guard(candidate, rate):
            pace, = state["queue"].values()
            assert candidate.mint == name and rate == 1.0 and pace.lock.locked()
            guard_due.append([name, us(loop.time()), us(pace.due)])
            return True
        return {"reference_guard": guard}

    old = harness["run_case"]
    replay = FunctionType(old.__code__, dict(old.__globals__, source_calls=extract),
                          old.__name__, old.__defaults__, old.__closure__)
    replay.__kwdefaults__ = old.__kwdefaults__
    result = replay(text, 100, residue=prior, fixture=fixture)
    target = (prior or 2100) * 1000
    assert wakeups[0] == [target, target - 1000]
    assert wakeups[1] == [target, target if wakes == 1 else target - 1000]
    assert all(b - a >= 2_100_000 for a, b in zip(dispatch, dispatch[1:]))
    assert dispatch[0] >= prior * 1000 and dispatch == [d[2] * 1000 for d in result["dispatch"]]
    lost = 0 if wakes == 1 else (2 if prior else 1)
    assert result["complete"] == (3 if wakes == 1 else 2)
    assert len(dispatch) == 6 - lost and dispatch == [prior * 1000 + i * 2_100_000 for i in range(6 - lost)]
    if wakes == 1:
        assert ["one", target, target] in guard_due
        assert result["statuses"] == ["verified"] * 3
    else:
        leg = "entry" if prior else "exit"
        assert result["statuses"] == [leg + " reference pacing incomplete", "verified", "verified"]
        assert ["one", target - 1000, target] in guard_due
        assert ["two", target - 1000, target] in guard_due  # the failed leg kept its prior due
        assert ["two", target, target] in guard_due
        assert [d[1] for d in result["dispatch"] if d[0] == "one"] == ([] if prior else ["entry"])
    result.update(dispatch_us=dispatch, wakeups_us=wakeups, guard_due_us=guard_due, lost_requests=lost)
    return result


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    raw = (BASE / "v3/data/entry_quotes.py").read_bytes()
    assert sha256(raw).hexdigest() == PIN
    harness = run_path(str(BASE / "clock_model.py"))
    text = raw.decode("utf-8-sig")
    original_sleep = asyncio.sleep
    cases = {}
    for label, prior in (("exit", 0), ("prior", 500)):
        for count, suffix in ((1, "once"), (2, "twice")):
            cases[label + "_" + suffix] = _case(harness, text, prior, count)
    assert asyncio.sleep is original_sleep
    return {"sha256": PIN, "cases": cases}
