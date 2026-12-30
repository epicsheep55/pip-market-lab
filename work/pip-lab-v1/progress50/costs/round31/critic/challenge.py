"""Independent inverse-price tests. Invented inputs, no evidence or live decisions."""
from fractions import Fraction


# Prices below are integer millionths of a dollar per SOL. Each lamport thus
# contributes price / BILLION millionths of a dollar. All sale amounts are micro.
BILLION = 1_000_000_000
SALE = 491_373
SETUPS = ((0, 40_000), (750_000, 40_000), (1_500_000, 40_000), (1_500_000, 5_000))
STEPS = (10_000, 1)  # cent and one-millionth USD/SOL grids


def _ceilings(sale, rent, entry):
    """Largest integer price on the micro-dollar grid passing each test."""
    # Invert the scanner: each available pair of whole $0.0001 allowances
    # buys $2/SOL of price range. No per-leg rounding operation is needed.
    pairs = (sale - 475_000) // 200
    # 20 * (mark - exit fee) > 17 * (principal + entry cost + deposit).
    # Both cross-products are integers, so subtract one BEFORE division.
    numerator = (20 * min(sale, 485_000) - 17 * 500_000) * BILLION
    return {
        "scanner": pairs * 2_000_000,
        "cap": 120_000 * BILLION // (rent + entry),
        "recovery": (sale - 475_000) * BILLION // (entry + 50_000),
        "mark": (numerator - 1) // (1_000_000 + 17 * (rent + entry)),
    }


def challenge(evaluate):
    """Return the number of distinct synthetic packets compared."""
    cases = set()
    for rent, entry in SETUPS:
        for limit in _ceilings(SALE, rent, entry).values():
            for step in STEPS:
                last = (limit // step) * step
                cases.update((price, SALE, rent, entry) for price in (last, last + step))

    # At $45 the scanner needs 479600, even though the exact two allowances
    # need only 479500. Prepared fees of 40000 + 50000 are separate.
    cases.update((45_000_000, sale, 0, 40_000) for sale in (479_599, 479_600))
    # Equality on the sale-limited branch: 481550 - 3000 = 0.85 * 563000.
    cases.update((60_000_000, sale, 1_000_000, 50_000) for sale in (481_550, 481_551))
    # Equality on the capped branch: 485000 - 19200 = 0.85 * 548000.
    cases.update((p, 515_000, 75_000, 50_000) for p in (383_999_999, 384_000_000))
    # 20000 micro-dollars per leg represents 50000 lamports only at $400.
    cases.update((p, 515_000, 25_000, 50_000) for p in (400_000_000, 400_000_001))
    cases.add((60_000_000, 500_000, 25_000, 50_000))

    results = {}
    for packet in sorted(cases):
        price, sale, rent, entry = packet
        out = evaluate(Fraction(price, 1_000_000), sale, rent, entry)
        expected = {k: price <= v for k, v in _ceilings(sale, rent, entry).items()}
        for key, verdict in expected.items():
            assert out[key] is verdict, (packet, key, verdict, out[key])
        results[packet] = expected

    # Isolated counterexamples. Other checks pass on the strict-mark ties.
    for tie in ((60_000_000, 481_550, 1_000_000, 50_000),
                (384_000_000, 515_000, 75_000, 50_000)):
        assert {k for k, passed in results[tie].items() if not passed} == {"mark"}
    near = results[45_000_000, 479_599, 0, 40_000]
    assert 479_599 - 2 * 2_250 >= 475_000 and not near["scanner"] and near["recovery"]
    assert 500_000 - 40_000 < 475_000 and all(results[60_000_000, 500_000, 25_000, 50_000].values())
    assert 515_000 - 40_000 == 475_000 and not results[400_000_001, 515_000, 25_000, 50_000]["recovery"]
    return len(results)
