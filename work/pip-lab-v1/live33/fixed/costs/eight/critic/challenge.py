"""Synthetic micro-USDC and lamport costs. No lot sizing or execution claim."""

_U = 10**17
_MAX = 2**64 - 1


def _scaled(text):
    integer, _, decimals = text.partition(".")
    return int(integer + decimals.ljust(14, "0"))


def _first(ok):
    lo, hi = 0, _MAX
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    if ok(lo) or not ok(hi):
        raise AssertionError("threshold not bracketed")
    return hi


def _independent(p, sol, rate, buy, sell, rent):
    # With 14 fractional price digits, the SOL integer is exactly the
    # value of one lamport expressed in 10^-17 microdollars.
    lamport = _scaled(sol)
    usd = _scaled(rate) * 1000
    entry = max(p * _U, p * usd) + buy * lamport
    locked = entry + rent * lamport

    def credit(back):
        return min(back * _U, back * usd) - sell * lamport

    return dict(status="conditional",
                need_locked=_first(lambda back: credit(back) >= locked),
                need_returned=_first(lambda back: credit(back) >= entry),
                cap_80=locked <= 800_000 * _U, cap_62=locked <= 620_000 * _U,
                floor_ok=min(p * _U, p * usd) >= 400_000 * _U)


def tests(fn) -> int:
    calls = 0
    seen = set()

    def compare(args, expected):
        nonlocal calls
        actual = fn(*args)
        calls += 1
        if type(actual) is not dict:
            raise AssertionError(("result type", calls))
        for key, want in expected.items():
            if key not in actual or type(actual[key]) is not type(want) or actual[key] != want:
                raise AssertionError((args, key, want, actual.get(key)))

    def probe(*terms, extra=()):
        result = _independent(*terms)
        locked, released = result["need_locked"], result["need_returned"]
        for back in (released - 1, released, locked - 1, locked, *extra):
            args = (*terms, back)
            if args not in seen:
                seen.add(args)
                compare(args, dict(result, restores=back >= locked))
        return result

    for principal in (400_000, 600_000, 800_000):
        for rate in ("0.995", "1", "1.005"):
            result = probe(principal, "60", rate, 21_000, 50_000, 754_475,
                           extra=(principal, principal + 1))
            if rate == "1":
                assert result["need_locked"] == principal + 49_529
                assert result["need_returned"] == principal + 4_260
        probe(principal, "0.01", "1", 1, 1, 0, extra=(1, _MAX))
    # At both caps the entry charge matters separately. Swapping the two
    # fees changes cap feasibility while both recovery amounts stay fixed.
    for deposit, cap in ((379_000, "cap_62"), (3_979_000, "cap_80")):
        equal = probe(600_000, "50", "1", 21_000, 50_000, deposit)
        swapped = probe(600_000, "50", "1", 50_000, 21_000, deposit)
        over = probe(600_000, "50", "1", 21_000, 50_000, deposit + 1)
        assert equal[cap] and not swapped[cap] and not over[cap]
        for key in ("need_returned", "need_locked"):
            assert equal[key] == swapped[key]
    # Minimal adverse deviation in either direction raises the required
    # reverse at an otherwise integral boundary. The floor is independent.
    for rate in ("0.99999999999999", "1.00000000000001"):
        probe(400_000, "60", rate, 21_000, 50_000, 0)
    probe(400_000, "60.00000000000001", "1", 21_000, 50_000, 0)
    probe(800_000, "100000", "0.995", 50_000, 50_000, 5_000_000)

    baseline = [400_000, "60", "1", 21_000, 50_000, 754_475, 449_529]
    for pos in range(1, 7):
        args = baseline.copy()
        args[pos] = None
        compare(args, dict(status="unknown", need_locked=None, need_returned=None, restores=None))
    for pos, values in enumerate((
        (500_000, 820_000, 400_000.0, "400000", True),
        ("0.00999999999999", "100000.00000000000001", "60.000000000000001", 60, "6e1"),
        ("0.99499999999999", "1.00500000000001", "1.000000000000001", 1, "NaN"),
        (0, -1, 50_001, 21_000.0, True),
        (0, -1, 50_001, "50000", False),
        (-1, 5_000_001, 0.0, False),
        (0, -1, _MAX + 1, 449_529.0, True),
    )):
        for bad in values:
            args = baseline.copy()
            args[pos] = bad
            try:
                fn(*args)
            except ValueError:
                calls += 1
            else:
                raise AssertionError(("bad monetary input accepted", pos, bad))
    return calls
