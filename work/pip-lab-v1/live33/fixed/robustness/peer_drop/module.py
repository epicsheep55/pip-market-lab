"""Three simultaneous eligible preview tasks sharing one client. Integer virtual ms."""

PACE = 2100
QUEUE = 20000
REQUEST = 4500
PAIR = 12000
MIGRATION = 90000
QUOTE = 60000
OBSERVATION = 120000

# Five reference priority inputs: chart, developer, volume, accumulation, migration.
# Prepared synthetic candidates meet all unrelated gates. No market-roster front boost.
SCORES = ((0, 1, 0, 1, 1), (1, 1, 1, 1, 1), (1, 0, 0, 1, 1))
ORDER = sorted(range(3), key=lambda i: (False, sum(SCORES[i]), SCORES[i][0]), reverse=True)


def schedule(leg_ms, *, due_ms=0, prior_ms=(0, 0, 0)):
    """Use queue order for migration input. Batch begins at t=0 with no external waits."""
    if not (type(leg_ms) is int and 0 < leg_ms < 4000 and type(due_ms) is int
            and 0 <= due_ms <= PACE and len(prior_ms) == 3
            and all(type(x) is int and x >= 0 for x in prior_ms)):
        raise ValueError("Invalid artificial timeline")
    now = 0
    pairs = []
    for index, age in zip(ORDER, prior_ms, strict=True):
        row = dict(index=index, queue_wait_ms=now, starts_ms=[], prior_ms=age)
        pairs.append(row)
        result = "complete"
        if now >= QUEUE:
            result = "queue timeout"
        elif age + now > MIGRATION:
            result = "expired at lock"
        else:
            for side in ("entry", "exit"):
                now = min(QUEUE, max(now, due_ms))
                if now >= QUEUE:
                    result = side + " timeout"
                    break
                # The real leg advances pacing before the eligibility recheck.
                due_ms = now + PACE
                if age + now > MIGRATION:
                    result = "expired before " + side
                    break
                row["starts_ms"].append(now)
                if now + leg_ms >= QUEUE:
                    now = QUEUE
                    result = side + " timeout"
                    break
                now += leg_ms
            if result == "complete":
                if now - row["starts_ms"][0] > PAIR:
                    result = "pair expired"
                elif age + now > MIGRATION:
                    result = "expired at completion"
        row.update(end_ms=now, status=result, pair_ok=result == "complete",
                   max_prior_at_pair_ms=MIGRATION-now if result == "complete" else None)
    for row in pairs:
        row["migration_current_at_gather"] = row["prior_ms"] + now <= MIGRATION
        row["entry_lifetime_left_ms"] = (QUOTE - now + row["starts_ms"][0]
                                           if row["pair_ok"] else None)
    return dict(gather_ms=now, pairs=pairs, complete=sum(p["pair_ok"] for p in pairs),
                max_migration_prior_at_gather_ms=MIGRATION-now,
                max_observation_prior_at_gather_ms=OBSERVATION-now,
                request_count=sum(len(p["starts_ms"]) for p in pairs))


def run():
    fast = schedule(100, prior_ms=(87800, 83600, 79400))
    slow = schedule(3000, prior_ms=(84000, 78000, 72000))
    for result, ends, limits, left in (
        (fast, [2200, 6400, 10600], [87800, 83600, 79400], [49400, 53600, 57800]),
        (slow, [6000, 12000, 18000], [84000, 78000, 72000], [42000, 48000, 54000]),
    ):
        rows = result["pairs"]
        assert result["complete"] == 3 and result["request_count"] == 6
        assert [r["end_ms"] for r in rows] == ends
        assert [r["max_prior_at_pair_ms"] for r in rows] == limits
        assert [r["entry_lifetime_left_ms"] for r in rows] == left
        assert [r["migration_current_at_gather"] for r in rows] == [False, False, True]
        assert result["max_migration_prior_at_gather_ms"] == limits[-1]
    timeout = schedule(3500)
    carry = schedule(3000, due_ms=2050)
    for result in (timeout, carry):
        assert result["gather_ms"] == QUEUE and result["complete"] == 2
        assert result["pairs"][-1]["status"] == "exit timeout"
        assert result["pairs"][-1]["entry_lifetime_left_ms"] is None
    assert timeout["pairs"][-1]["starts_ms"] == [14000, 17500]
    assert carry["pairs"][-1]["starts_ms"] == [14050, 17050]
    assert ORDER == [1, 2, 0]
    # Check both sides of the gather limit, for every queue position.
    boundaries = []
    for leg, limit in ((100, 79400), (3000, 72000)):
        for delta in (-1, 0, 1):
            result = schedule(leg, prior_ms=(limit + delta,) * 3)
            current = [r["migration_current_at_gather"] for r in result["pairs"]]
            assert current == [delta <= 0] * 3
            assert result["complete"] == (3 if delta <= 0 else 2)
            boundaries.append(dict(leg_ms=leg, prior_ms=limit+delta, current=current,
                                   complete=result["complete"]))
    return dict(queue_order=ORDER, ballot_order=[0, 1, 2], simultaneous_requests=1,
                batch_ms=QUEUE, pacing_ms=PACE, request_cap_ms=REQUEST, pair_cap_ms=PAIR,
                fast=fast, slow=slow, timeout=timeout, carry=carry, boundaries=boundaries)
