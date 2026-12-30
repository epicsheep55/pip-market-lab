"""Integer milliseconds. Synthetic simultaneous admission, three serialized pairs."""


def schedule(service, final_cpu=0):
    # Completion of each transport must precede its asynchronous timeouts.
    # The last synchronous tail has no cancellation delivery point.
    due = elapsed = 0
    pairs = []
    for i in range(3):
        stamps = []
        for leg in range(2):
            start = max(due, elapsed)
            stamps.append(start)
            due = start + 2100
            elapsed = start + service
            assert 0 < service < 4000 and elapsed < 20000
            if i == 2 and leg == 1:
                elapsed += final_cpu
        pairs.append((*stamps, elapsed))
    return pairs


def within(stamp, now, ttl):
    return 0 <= now - stamp <= ttl


def checked(pair, migration):
    entry, exit_, end = pair
    return (entry <= exit_ <= end <= entry + 12000 and
            all(within(migration, t, 90000) for t in pair))


def quoted(pair, at):
    entry, exit_, _ = pair
    return (0 <= exit_ - entry <= 12000 and
            within(entry, at, 60000) and within(exit_, at, 60000))


def run():
    tails = [79, 80, 81, 100]
    finals = [schedule(3320, cpu)[-1] for cpu in tails]
    assert all(checked(p, 0) and quoted(p, p[-1]) for p in finals)
    assert finals[-1] == (13280, 16600, 20020)
    assert all(p[-1] - tail == 19920 for p, tail in zip(finals, tails, strict=True))
    # Strict monotonic endpoint. Reaching the deadline consumes all remaining time.
    guarded = [tail for tail, p in zip(tails, finals, strict=True) if p[-1] < 20000]
    assert guarded == [79]

    fast = schedule(100)
    assert fast == [(0, 2100, 2200), (4200, 6300, 6400), (8400, 10500, 10600)]
    first, _, third = fast
    migration_at = -87800
    assert checked(first, migration_at)
    assert within(migration_at, 2200, 90000) and not within(migration_at, 2201, 90000)
    observed = -119999
    assert within(observed, 1, 120000) and not within(observed, 2, 120000)
    assert not within(observed, third[0], 120000) and checked(third, 0)
    ballot, review, publication = 10700, 10800, 11000
    for at in (ballot, review, publication):
        assert all(quoted(p, at) for p in fast)
        assert not within(migration_at, at, 90000) and not within(observed, at, 120000)
    latest = max(p[0] for p in fast) + 60000
    assert quoted(first, 60000) and not quoted(first, 60001)
    assert not quoted(first, latest) and quoted(third, latest)
    # A wall clock stepping back 1 ms at expiry can still exceed publication.
    elapsed = latest + 1
    wall = elapsed - 1
    assert publication < wall <= latest and not any(quoted(p, elapsed) for p in fast)
    assert not quoted(third, third[1] - 1)
    return dict(transport_ms=19920, end_ms=finals[-1][-1], final_pair_age_ms=6740,
                tails_ms=tails, allowed_tail_ms=guarded, expired_observation_ms=2,
                expired_migration_ms=2201, last_deadline_ms=latest, stale_elapsed_ms=elapsed)
