"""Bounded synthetic challenge to the frozen twelve-position schedule."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path


SCHEDULE = Path(__file__).with_name("schedule.py")
PIN = "9408ecd6d75b312162c55033071310a511de578f2779dda077fc3d3a0634ecb5"


def _full():
    return [dict(position=j, rows=[
        dict(slot=k, coin=3*(j-1)+k, pool=100+3*(j-1)+k, amount=amount,
             selected=True, preflight=True, started=False)
        for k, amount in enumerate((500000, 750000, 820000), 1)])
        for j in range(1, 13)]


def proof():
    checks = 0

    def require(ok, reason):
        nonlocal checks
        if not ok:
            raise ValueError(reason)
        checks += 1

    require(sha256(SCHEDULE.read_bytes()).hexdigest() == PIN, "schedule changed")
    schedule = run_path(str(SCHEDULE))["schedule"]

    def run(cycles, assigned):
        results = schedule(cycles)
        require([(p["position"], p["arm"]) for p in results] ==
                list(enumerate("ABBABAABABBA", 1)), "slot moved or reallocated")
        counts = [sum(row["state"] == "assigned" for row in p["rows"]) for p in results]
        require(max(counts) <= 3 and sum(counts) == assigned, "opportunity count")
        coins = [row["coin"] for p in results for row in p["rows"] if row["state"] == "assigned"]
        require(len(set(coins)) == assigned, "duplicate opportunity")
        return results

    full = run(_full(), 36)
    for block in (1, 2, 3):
        for arm in ("A", "B"):
            require(sum(len(p["rows"]) for p in full if p["block"] == block and p["arm"] == arm)
                    == 6, "maximum opportunities per arm in a full block")
    # Position 6 is assigned A regardless of observation completeness.
    cycles = _full()
    cycles[5]["rows"] = []
    empty = run(cycles, 33)
    require(empty[5]["state"] == "skipped" and empty[5]["rows"] == []
            and empty[:5] == full[:5] and empty[6:] == full[6:], "empty slot shifted tail")
    cycles[5]["rows"] = None
    missing = run(cycles, 15)
    require(missing[:5] == full[:5] and all(p["state"] == "unresolved" for p in missing[5:]),
            "missing slot did not close scheduling")
    cycles = _full()
    cycles[5]["rows"][1]["coin"] = None
    partial = run(cycles, 16)
    require(partial[:5] == full[:5] and partial[5]["rows"][0] == full[5]["rows"][0],
            "missing identity erased earlier assignments")
    require([row["state"] for row in partial[5]["rows"]] ==
            ["assigned", "unknown_identity", "unresolved"], "incorrect partial position")
    require(all(p["state"] == "unresolved" for p in partial[5:]), "identity gap lost")

    for boundary in (4, 8):
        cycles = _full()
        first = cycles[boundary-1]["rows"][-1]
        repeat = cycles[boundary]["rows"][0]
        repeat["coin"] = first["coin"]
        require(repeat["pool"] != first["pool"] and repeat["amount"] != first["amount"],
                "fixture did not change both size and pool")
        result = run(cycles, 35)
        require(result[boundary]["rows"][0]["state"] == "repeat" and
                result[boundary]["rows"][1:] == full[boundary]["rows"][1:],
                "new block replaced or reordered the repeat")
        require(result[:boundary] == full[:boundary] and result[boundary+1:] == full[boundary+1:],
                "new block reset history")
    return {
        "checks": checks,
        "maximum_opportunities": 36,
        "maximum_leg_starts": 72,
        "synthetic_assignments": dict(full=36, empty_sixth=33, missing_sixth=15,
                                      unknown_second_identity_in_sixth=16,
                                      repeat_at_either_block_boundary=35),
        "decision": "The known empty sixth position consumes its assignment. Missing history preserves earlier assignments and leaves the remaining positions unresolved.",
        "disproof": "Moving a coin across either four-position boundary, changing both size and pool, still leaves its later slot unused.",
        "limits": "The ceiling assumes at most three selected coins per position and at most one entry and one reverse leg each, with no retry. These are opportunities, not measured calls or completed quotes.",
    }
