"""A quoted gross return alone gives a one-sided test for the same 500000 lot.

The reported 499842 is a gross quote. No guaranteed minimum was supplied.
At par, with equal per-leg gas and no rent, a minimum no larger than gross
can recover at most gross minus two charges. Equality is possible under
this inequality alone, so the bound is tight. Gross at or above the
threshold leaves the cost result unresolved without a lower bound.

Amounts are raw USDC or microdollars at assumed par. No intermediate
quantity or price is inferred. The separate invented leg below illustrates
slippage arithmetic only and supplies no assumption about the report.
"""


def bound(gross: int, gas: int) -> dict:
    if type(gross) is not int or gross <= 0 or type(gas) is not int or gas < 0:
        raise ValueError("Expected positive integer gross and nonnegative integer gas")
    threshold = 475_000 + 2 * gas
    return {
        "gross": gross,
        "gas": gas,
        "need95": threshold,
        "net_upper": gross - 2 * gas,
        "shortfall_at_least": max(0, threshold - gross),
        "status": "ruled_out" if gross < threshold else "unresolved",
    }


def _valid_synthetic_leg(out: int, minimum: int, bps: int) -> bool:
    # data/entry_quotes.py:315-321. Check only the public integer
    # slippage relations for this invented leg, including strict tolerance.
    return (all(type(n) is int for n in (out, minimum, bps))
            and 0 < minimum <= out and 0 <= bps <= 75
            and abs(10_000 * minimum - (10_000 - bps) * out) < 10_000
            and 10_000 * minimum >= 9_925 * out)


def example() -> dict:
    alternatives = []
    for minimum, bps in ((515_000, 0), (514_897, 2)):
        assert _valid_synthetic_leg(515_000, minimum, bps)
        alternatives.append({"minimum": minimum, "bps": bps,
                             "meets95": minimum - 40_000 >= 475_000})
    return {
        "principal": 500_000,
        "reported_gross_only": [bound(499_842, g) for g in (20_000, 30_000)],
        "invented_leg": {**bound(515_000, 20_000), "alternatives": alternatives},
    }


def tests() -> int:
    count = 0
    for gas, cutoff in ((20_000, 515_000), (30_000, 535_000)):
        for step in (-1, 0, 1):
            gross = cutoff + step
            row = bound(gross, gas)
            assert row["status"] == ("ruled_out" if step < 0 else "unresolved")
            assert row["net_upper"] == 475_000 + step
            assert row["shortfall_at_least"] == max(0, -step)
            # Gross itself attains the upper bound. Smaller values never beat it.
            for minimum in (1, gross - 1, gross):
                net = minimum - 2 * gas
                assert net <= row["net_upper"]
                assert (net == row["net_upper"]) == (minimum == gross)
                assert row["status"] != "ruled_out" or net < 475_000
            count += 1
    for out, minimum, bps, valid in (
        (515_000, 515_000, 0, True),
        (515_000, 514_897, 2, True),
        (515_000, 514_999, 0, False),
        (515_000, 515_001, 0, False),
        (515_000, 511_138, 75, True),
        (515_000, 511_137, 75, False),
        (515_000, 511_086, 76, False),
    ):
        assert _valid_synthetic_leg(out, minimum, bps) is valid
        count += 1
    invented = example()["invented_leg"]
    assert invented["status"] == "unresolved"
    assert [v["meets95"] for v in invented["alternatives"]] == [True, False]
    return count + 2
