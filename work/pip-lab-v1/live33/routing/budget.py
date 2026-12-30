"""PIP-465. Synthetic, deterministic timing of the existing pair lock.

No providers, timers, candidate data or market validation. A simulated
completion says only that two fixture delays fit, never that a price is valid.
"""
from ast import literal_eval
from functools import cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent


@cache
def policy():
    data = json.loads((HERE / "Baseline.json").read_bytes())
    entry = data["data/entry_quotes.py"]["snippets"]
    pipe = data["core/pipeline.py"]["snippets"]
    assert "asyncio.gather" in " ".join(pipe["624"]) and "self._routes" in " ".join(pipe["624"])
    assert entry["395"][-2].strip() == "deadline = time.monotonic() + _BATCH_SECONDS"
    assert entry["395"][-1].strip() == "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:"
    assert entry["261"][0].strip() == "pace.due = time.monotonic() + _GAP"
    assert "await asyncio.sleep(wait)" in " ".join(entry["251"])
    assert "quote timed out" in entry["435"][-1]
    assert "asyncio.timeout(4.5)" in " ".join(data["data/market_checks.py"]["snippets"]["60"])
    constants = {s.split("=")[0].strip(): int(literal_eval(s.split("=")[1].split("#")[0].strip()) * 1000)
                 for s in entry["22"]}
    assert constants == {"_GAP": 2100, "_BATCH_SECONDS": 20000, "_LEG_SECONDS": 4500}
    return constants["_GAP"], constants["_BATCH_SECONDS"]


def replay(latencies, carry=0, *, diagnostic=True):
    """All jobs released together. Use the shared monotonic timeline in ms.

    Carry models residual pacing only. No initial lock holder, cooldown, retry
    or bridge alternative. Each mock leg completes in under 4 seconds.
    """
    gap, deadline = policy()
    assert 1 <= len(latencies) <= 6 and type(carry) is int and 0 <= carry <= gap
    lock_free, next_send = 0, carry
    results = []
    for delays in latencies:
        assert len(delays) == 2 and all(type(x) is int and 0 < x < 4000 for x in delays)
        sent = []
        cursor = lock_free
        status = "two delays fit"
        stage = "completed"
        if cursor >= deadline:
            stage, status = "waiting for lock", "entry quote timed out"
        else:
            for leg, delay in zip(("entry", "exit"), delays, strict=True):
                start = max(cursor, next_send)
                finish = start + delay
                if start == deadline or finish == deadline:
                    raise ValueError("Exact deadline tie needs event ordering")
                if start > deadline:
                    stage, status = "pacing before " + leg, leg + " quote timed out"
                    cursor = deadline
                    break
                sent.append(start)
                next_send = start + gap
                if finish > deadline:
                    stage, status = leg + " in progress", leg + " quote timed out"
                    cursor = deadline
                    break
                cursor = finish
        lock_free = cursor
        record = {"status": status, "starts_ms": sent, "end_ms": cursor}
        if diagnostic:
            record.update(stage=stage, dispatch_count=len(sent))
        results.append(record)
    return results


def check():
    cases = {
        "fast": ([(100, 100)] * 3, 0, "completed", 2),
        "near_limit": ([(3300, 3300)] * 3, 0, "completed", 2),
        "slow": ([(3500, 3500)] * 3, 0, "exit in progress", 2),
        "residual_gap": ([(3900, 3900)] * 3, 2100, "entry in progress", 1),
        "paced_exit": ([(3900, 3900)] * 2 + [(200, 100)], 2100, "completed", 2),
        "queued_fourth": ([(3500, 3500)] * 4, 0, "waiting for lock", 0),
        "paced_entry": ([(3900, 3900)] * 2 + [(3900, 50), (100, 100)], 0, "pacing before entry", 0),
        "pace_timeout_exit": ([(3001, 3001)] * 3 + [(100, 100)], 0, "pacing before exit", 1),
    }
    result = {}
    for name, (delays, carry, stage, count) in cases.items():
        profile = replay(delays, carry)
        tail = profile[-1]
        assert (tail["stage"], tail["dispatch_count"]) == (stage, count), (name, profile)
        result[name] = profile
    assert result["fast"][-1]["end_ms"] == 10600
    assert result["near_limit"][-1]["end_ms"] == 19800
    assert result["slow"][-1]["starts_ms"] == [14000, 17500]
    assert result["queued_fourth"][-1]["status"] == result["residual_gap"][-1]["status"]
    # For ordinary independent two-leg reads, earliest next start follows
    # max(previous delay, 2100). This separate expression supplies a bound.
    gap, deadline = policy()
    trials = 0
    for pair_delays in product((151, 2099, 2100, 3201, 3501, 3901), repeat=3):
        requests = [(d, d) for d in pair_delays]
        for carry in (0, 2100):
            profile = replay(requests, carry)
            before = replay(requests, carry, diagnostic=False)
            assert before == [{k: r[k] for k in ("status", "starts_ms", "end_ms")} for r in profile]
            flat = [t for row in profile for t in row["starts_ms"]]
            assert all(b - a >= gap for a, b in zip(flat, flat[1:]))
            assert all(0 <= t < deadline for t in flat)
            for i, d in enumerate(pair_delays):
                end = carry + sum(2 * max(gap, t) for t in pair_delays[:i]) + max(gap, d) + d
                assert (profile[i]["stage"] == "completed") == (end < deadline)
            trials += 1
    return {"fixture_only": True, "cases": result, "unchanged_dispatch_scenarios": trials,
            "source_projection_sha256": sha256((HERE / "Baseline.json").read_bytes()).hexdigest()}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
