"""PIP-462. Synthetic generic reference quotes only. No scanner imports."""

_HALF = 500_000
_U64 = (1 << 64) - 1
_VALID = dict(verified=True, age_ms=60_000, span_ms=12_000)


def _pair(entry=_HALF, back=515_000, units=42, impact="0.5"):
    return dict(entry_quote_raw=entry, tokens_quote_raw=units,
                reverse_input_raw=units, return_quote_raw=back, impact_pct=impact)


def _expected(entry, verdict, net=None, need=None, shortfall=None):
    measured = verdict != "unavailable"
    return dict(coverage=measured, exact_half=measured and entry == _HALF,
                verdict=verdict, net_micro=net, need_back=need,
                shortfall_micro=shortfall, live_authority=False, verified_trades=0)


def _priced(entry, gas, back, boundary, **pair_args):
    # Independently hand-sized thresholds must be minimal to a single micro.
    if not 20 * (boundary - 1 - 2 * gas) < 19 * entry <= 20 * (boundary - 2 * gas):
        raise AssertionError("bad test threshold")
    net = back - gas - gas
    verdict = "meets_95" if 20 * net >= 19 * entry else "fails_95"
    expected = _expected(entry, verdict, net, boundary, max(0, boundary - back))
    return entry, gas, _pair(entry, back, **pair_args), _VALID, expected


def _cases():
    thresholds = (
        (_HALF, 20_000, 515_000), (_HALF, 30_000, 535_000),
        (750_000, 20_000, 752_500), (800_000, 20_000, 800_000),
        (820_000, 20_000, 819_000), (1_000_000, 20_000, 990_000),
    )
    for principal, gas, need in thresholds:
        for back in (1, need - 1, need, need + 1, _U64):
            yield _priced(principal, gas, back, need)

    # Same pair as the first equality case. Only gas changes.
    yield _priced(_HALF, 30_000, 515_000, 535_000)
    yield 820_000, 20_000, _pair(820_000, 793_614), _VALID, _expected(
        820_000, "fails_95", 753_614, 819_000, 25_386)
    yield _priced(_HALF, 20_000, 515_000, 515_000, units=1, impact="0")
    yield _priced(_HALF, 20_000, 515_000, 515_000, units=_U64, impact="1.000")
    for principal in (750_000, 800_000, 820_000, 1_000_000):
        yield principal, 30_000, _pair(principal), _VALID, _expected(principal, "unpriced")
    for fee in (0, -1, 19_999, 20_001, 29_999, 30_001, 20_000.0, True, None, "20000"):
        yield _HALF, fee, _pair(), _VALID, _expected(_HALF, "unpriced")
    for impact in ("1.000001", "100"):
        for back in (1, 600_000):
            yield _HALF, 20_000, _pair(back=back, impact=impact), _VALID, _expected(
                _HALF, "impact_veto")

    absent = _expected(_HALF, "unavailable")
    priced = _expected(_HALF, "meets_95", 475_000, 515_000, 0)
    for age, span in ((0, 0), (1, 0), (12_000, 12_000), (60_000, 0)):
        yield _HALF, 20_000, _pair(), dict(verified=True, age_ms=age, span_ms=span), priced
    for age, span in ((60_001, 12_000), (60_000, 12_001), (11_999, 12_000),
                      (0, -1), (-1, 0), (True, 1), (1, True), (100.0, 1),
                      (100, 1.0), (100, None), (None, 0), ("100", 0), (1, "1")):
        yield _HALF, 20_000, _pair(), dict(verified=True, age_ms=age, span_ms=span), absent
    yield _HALF, 20_000, _pair(), {}, absent
    for verified in (False, 1, "yes", None):
        yield _HALF, 20_000, _pair(), dict(_VALID, verified=verified), absent
    for amount in (499_999, 500_001, 749_999, 750_001, 800_001, 820_001,
                   999_999, 1_000_001, 400_000, 600_000):
        yield amount, 20_000, _pair(amount), _VALID, absent
    for plan in (750_000, 820_000, 500_000.0, "500000", None):
        yield plan, 20_000, _pair(), _VALID, absent
    for pair in (None, {}, [], dict(_pair(), extra=True), _pair(820_000),
                 dict(_pair(), reverse_input_raw=41), dict(_pair(), reverse_input_raw=43)):
        yield _HALF, 20_000, pair, _VALID, absent
    for field in _pair():
        partial = _pair()
        del partial[field]
        yield _HALF, 20_000, partial, _VALID, absent
    for field in ("entry_quote_raw", "tokens_quote_raw", "reverse_input_raw", "return_quote_raw"):
        for invalid in (0, -1, _U64 + 1, True, None, float(_pair()[field]), str(_pair()[field])):
            yield _HALF, 20_000, dict(_pair(), **{field: invalid}), _VALID, absent
    # Equality of two broken token amounts does not make either a quantity.
    for invalid in (0, -1, _U64 + 1, True, 42.0, "42"):
        yield _HALF, 20_000, _pair(units=invalid), _VALID, absent
    for impact in ("", "NaN", "Infinity", "-0.000001", "100.000001", None, 1, 0.5, False):
        yield _HALF, 20_000, _pair(impact=impact), _VALID, absent


def tests(assess) -> int:
    """Count calls. Each validates all verdict fields, including withheld figures."""
    count = 0
    for plan, gas, pair, evidence, expected in _cases():
        count += 1
        got = assess(plan, gas, pair, **evidence)
        if type(got) is not dict:
            raise AssertionError((count, "expected a dict"))
        for field, value in expected.items():
            if field not in got or type(got[field]) is not type(value) or got[field] != value:
                raise AssertionError((count, plan, gas, pair, evidence, field, value, got))
    return count
