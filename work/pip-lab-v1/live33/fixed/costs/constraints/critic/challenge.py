"""Integer setup bounds for synthetic 500000 quotes. No fee is observed.

The high opening mark is only 485000 at par. Even before exit cost it
cannot beat 85% of 620000, so the cap cannot bind first in this exercise.
The cap test is retained independently in every probe.
"""

UNIT = 10**17
MAX_RENT = 5_000_000
POLICIES = {"zero": (0, 0), "best_policy": (1, 50_000), "ceiling": (50_000, 50_000)}


def _scaled(text):
    whole, _, fraction = text.partition(".")
    return int(whole + fraction.ljust(14, "0"))


def _last(holds):
    # -1 and MAX_RENT+1 are sentinel indices, never admissible deposits.
    yes, no = -1, MAX_RENT + 1
    while no - yes > 1:
        probe = (yes + no) // 2
        if holds(probe):
            yes = probe
        else:
            no = probe
    if yes >= 0 and not holds(yes):
        raise AssertionError("excluded lower neighbor")
    if no <= MAX_RENT and holds(no):
        raise AssertionError("admitted upper neighbor")
    return None if yes < 0 else yes


def _limits(sol, rate, back, worst, buy, sale):
    # One lamport is SOL_USD/1000 microdollars. Scaling by 10^17
    # makes an exact integer even at the last permitted decimal.
    l = _scaled(sol)
    fx = _scaled(rate) * 1000
    principal = max(500_000 * UNIT, 500_000 * fx)
    gross = min(back * UNIT, back * fx)
    mark = min(gross, worst * UNIT, 485_000 * UNIT, 485_000 * fx)

    def holds(rent):
        locked = principal + l * (rent + buy)
        return (locked <= 620_000 * UNIT
                and 20 * (gross - l * (sale + buy)) >= 19 * principal
                and 20 * (mark - l * sale) > 17 * locked)

    def restores(rent):
        return holds(rent) and gross - l * sale >= principal + l * (rent + buy)

    return dict(guard_max=_last(holds), combined_max=_last(restores))


def tests(fn) -> int:
    count = 0

    def check(sol, rate, back, worst=500_000):
        nonlocal count
        args = sol, rate, back, worst
        got = fn(*args)
        count += 1
        if type(got) is not dict:
            raise AssertionError("result type")
        for name, policy in POLICIES.items():
            bucket = got.get(name)
            if type(bucket) is not dict:
                raise AssertionError(("missing policy", name))
            for key, value in _limits(*args, *policy).items():
                if key not in bucket or type(bucket[key]) is not type(value) or bucket[key] != value:
                    raise AssertionError((args, name, key, value, bucket.get(key)))
        return got

    # Distinguish no possible setup from an exact zero-deposit boundary.
    assert check("60", "1", 474_999)["zero"]["guard_max"] is None
    assert check("60", "1", 475_000)["zero"]["guard_max"] is not None
    assert check("60", "1", 515_000, 425_000)["zero"]["guard_max"] is None
    only_zero = check("2000", "1", 500_000, 425_001)
    assert only_zero["zero"]["guard_max"] == only_zero["zero"]["combined_max"] == 0
    assert check("1000", "1", 550_001)["best_policy"]["combined_max"] == 0
    assert check("60", "1", 506_000)["ceiling"]["combined_max"] == 0

    # At 478000 the positive one-lamport opening fee changes recovery.
    for q in (477_999, 478_000, 478_001, 480_999, 481_000, 481_001,
              481_549, 481_550, 481_551, 505_999, 506_001, 515_000):
        check("60", "1", q)
    strict = check("31.25", "1", 515_000)
    assert strict["ceiling"]["guard_max"] == 2_149_999
    # The available token mark can bind even if return and cap allow more.
    for value in (430_549, 430_550, 430_551, 481_549, 481_550, 481_551):
        check("60", "1", 515_000, value)
    for sol in ("31.24999999999999", "31.25000000000001"):
        check(sol, "1", 515_000)
    for rate, first in (("0.995", 483_418), ("1.005", 483_375)):
        for q in (first - 1, first, 515_000):
            answer = check("60", rate, q)
            assert (answer["ceiling"]["guard_max"] is not None) == (q >= first)
    for rate in ("0.99999999999999", "1.00000000000001"):
        check("60", rate, 481_000)
    full = check("0.01", "1", 2**64 - 1)
    for name in POLICIES:
        assert full[name]["guard_max"] == full[name]["combined_max"] == MAX_RENT
    check("100000", "1", 2**64 - 1)
    check("0.01", "1", 1, 1)

    for pos, values in enumerate((
        (None, 60, "0.00999999999999", "100000.00000000000001",
         "60.000000000000001", "6e1", "NaN"),
        (None, True, 1, "0.99499999999999", "1.00500000000001",
         "1.000000000000001", " 1", "1\n"),
        (None, True, 0, -1, 2**64, 515_000.0, "515000"),
        (None, False, 0, -1, 500_000.0, "500000"),
    )):
        for bad in values:
            args = ["60", "1", 515_000, 500_000]
            args[pos] = bad
            try:
                fn(*args)
            except ValueError:
                count += 1
            else:
                raise AssertionError(("invalid input accepted", pos, bad))
    return count
