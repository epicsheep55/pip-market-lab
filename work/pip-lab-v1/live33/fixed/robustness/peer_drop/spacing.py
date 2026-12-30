"""Independent pacing model. Integer microseconds, one client, no imports or waits."""

GAP = 2_100_000
TIMEOUT = 20_000_000
PAIR = 12_000_000
ZERO = (0,) * 6


def simulate(delays, *, prior=0, service=100_000, corrected=False):
    """Only the last synchronous guard before each dispatch consumes CPU time."""
    if (len(delays) != 6 or any(type(x) is not int or x < 0 for x in (*delays, prior, service))
            or prior > GAP or not 0 < service < 4_000_000):
        raise ValueError("invalid synthetic input")
    now, due = 0, prior
    # If the first holder never waits for pacing before its first callback, the
    # two sibling tasks only start timing once the first request yields control.
    siblings = 0 if prior else delays[0]
    if siblings >= TIMEOUT:
        raise ValueError("the model requires an initial request or pacing yield")
    deadlines = [TIMEOUT, siblings + TIMEOUT, siblings + TIMEOUT]
    dispatch, statuses = [], []
    for candidate, deadline in enumerate(deadlines):
        status = "complete"
        for side in range(2):
            if max(now, due) >= deadline:
                now = max(now, deadline)
                status = "lock or pace timeout"
                break
            now = max(now, due)
            due = now + GAP
            if side == 0:
                entry_clock = now
            now += delays[2 * candidate + side]
            if now >= deadline:
                status = "guard timeout"
                break
            if corrected:
                # Rebase under the pair lock, with no work before request entry.
                due = max(due, now + GAP)
            dispatch.append(now)
            now = min(now + service, deadline)
            if now >= deadline:
                status = "response timeout"
                break
        if status == "complete" and now - entry_clock > PAIR:
            status = "pair expired"
        statuses.append(status)
    gaps = [b - a for a, b in zip(dispatch, dispatch[1:])]
    return dict(dispatch_us=dispatch, gaps_us=gaps, min_gap_us=min(gaps, default=None),
                elapsed_us=now, deadlines_us=deadlines, complete=statuses.count("complete"),
                statuses=statuses, next_due_us=due)


def run():
    if not __debug__:
        raise RuntimeError("checks require assertions")
    rows = {}

    def example(name, delays, prior=0, service=100_000):
        old, new = (simulate(delays, prior=prior, service=service, corrected=fixed)
                    for fixed in (False, True))
        assert all(gap >= GAP for gap in new["gaps_us"])
        assert all(t < new["deadlines_us"][i // 2] for i, t in enumerate(new["dispatch_us"]))
        rows[name] = dict(delays_us=list(delays), prior_us=prior, service_us=service,
                          original=old, corrected=new)
        return old, new

    old, new = example("first", (250_000, *ZERO[1:]))
    assert old["dispatch_us"][:2] == [250_000, 2_100_000]
    assert new["dispatch_us"][:2] == [250_000, 2_350_000]
    old, new = example("one_us", (1, *ZERO[1:]))
    assert old["min_gap_us"] == GAP - 1 and new["min_gap_us"] == GAP
    old, new = example("prior_due", (250_000, 0, 80_000, 410_000, 0, 60_000), prior=650_000)
    assert old["min_gap_us"] == 1_690_000 and new["min_gap_us"] == GAP
    assert old["dispatch_us"][3:5] == [7_360_000, 9_050_000]
    assert new["dispatch_us"][3:5] == [7_690_000, 9_790_000]
    old, new = example("zero_work", ZERO, prior=GAP)
    assert old == new and new["elapsed_us"] == 12_700_000
    old, new = example("slow_service", (100_000,) * 6, prior=100_000, service=3_000_000)
    assert old["dispatch_us"] == new["dispatch_us"] and new["complete"] == 3
    for shift in (-1, 0, 1):
        delays = (1_500_000,) * 5 + (1_500_000 + shift,)
        old, new = example(f"receipt_{shift:+d}", delays, prior=400_000)
        assert old["elapsed_us"] == 12_500_000 + shift and old["complete"] == 3
        assert new["elapsed_us"] == TIMEOUT + min(shift, 0)
        assert new["complete"] == (3 if shift < 0 else 2)
    old, new = example("guard_expiry", (1_500_000,) * 6, prior=500_000)
    assert len(old["dispatch_us"]) == 6 and len(new["dispatch_us"]) == 5
    assert new["statuses"][-1] == "guard timeout" and new["elapsed_us"] == TIMEOUT
    return dict(gap_us=GAP, timeout_us=TIMEOUT, cases=rows)


def grid():
    """A closed-form cross-check in the short-response regime."""
    from itertools import product
    checked = broken = 0
    for residue in (0, 650_000, GAP):
        for delays in product((0, 1, 250_000), repeat=6):
            original = simulate(delays, prior=residue)
            corrected = simulate(delays, prior=residue, corrected=True)
            assert original["complete"] == corrected["complete"] == 3
            assert original["dispatch_us"] == [residue+i*GAP+delays[i] for i in range(6)]
            assert corrected["dispatch_us"] == [residue+i*GAP+sum(delays[:i+1]) for i in range(6)]
            assert corrected["min_gap_us"] >= GAP
            checked += 1
            broken += original["min_gap_us"] < GAP
    assert (checked, broken) == (2187, 2103)
    return dict(checked=checked, original_below_gap=broken, corrected_below_gap=0)
