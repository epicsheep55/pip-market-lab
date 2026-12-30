"""PIP-462. Independent reference-versus-candidate controls. All inputs are synthetic.

Staged and screen/before versions matched when compared. In data/entry_quotes.py
381–387 WSOL is excluded as a candidate. Lines 158–164 and 197–213 require the
candidate hop on the audited pool. Lines 311–315 and 406–427 bind the mints,
raw input, minimum lot, reverse sale, times and market. agents/proof.py 58–80
rechecks the stored identity and size. core/evidence_status.py 36 and 75 record
that coverage separately from the cost decision in agents/proof.py 103–116.

Counterexample: a fictional TOKEN pair returning 515000 at 20000 per leg
reaches 475000 and passes at equality. The same figures for a WSOL reference
cannot establish a candidate pair. Neither outcome grants authority.
"""

from itertools import product


def _candidate(**changes):
    packet = dict(kind="candidate", asset="TOKEN", buy_out="TOKEN", sell_in="TOKEN",
                  buy_in="USDC", sell_out="USDC", pool="P", buy_pool="P", sell_pool="P",
                  usdc_decimals=6, planned=500_000, entry=500_000, tokens=42, reverse=42,
                  back=499_842, impact_pct="0.25", age_ms=1000, span_ms=1000, verified=True)
    packet.update(changes)
    return packet


def _cases():
    # Hold both USDC amounts, venue labels, lot and proof flag fixed. Only one
    # combination can supply a candidate, even at the better invented return.
    for back, outcome in ((499_842, "fails_95"), (515_000, "meets_95")):
        for kind, asset, received, sold in product(("candidate", "reference"),
                                                   *[("TOKEN", "WSOL")] * 3):
            pair = _candidate(kind=kind, asset=asset, buy_out=received, sell_in=sold, back=back)
            valid = kind == "candidate" and asset == received == sold == "TOKEN"
            yield pair, 20_000, outcome if valid else "unavailable"

    # Consistent substitutions still fail the fixture's named scope.
    for pools in product(("P", "Q"), repeat=3):
        if pools != ("P", "P", "P"):
            yield _candidate(pool=pools[0], buy_pool=pools[1], sell_pool=pools[2]), 20_000, "unavailable"
    for change in (
        dict(asset="USDC", buy_out="USDC", sell_in="USDC"),
        dict(asset="OTHER", buy_out="OTHER", sell_in="OTHER"),
        dict(buy_in="WSOL"), dict(sell_out="WSOL"), dict(buy_in="WSOL", sell_out="WSOL"),
        dict(asset="token"), dict(verified=False), dict(verified=1), dict(age_ms=999),
        dict(age_ms=60_001), dict(kind="reference", approval=True),
    ):
        yield _candidate(**change), 20_000, "unavailable"
    partial = _candidate()
    del partial["sell_pool"]
    yield partial, 20_000, "unavailable"
    yield _candidate(route_approved=True), 20_000, "unavailable"

    # Equal numerical values alone cannot repair a decimal scale or wrong unit.
    for change in (
        dict(usdc_decimals=9), dict(usdc_decimals=6.0), dict(usdc_decimals="6"),
        dict(usdc_decimals=9, planned=500_000_000, entry=500_000_000, back=499_842_000),
        dict(usdc_decimals=3, planned=500, entry=500, back=500),
        dict(planned=500_001), dict(entry=499_999), dict(planned=750_000, entry=750_000),
        dict(planned=500_000.0), dict(entry=500_000.0), dict(entry="500000"),
        dict(reverse=41), dict(reverse=43), dict(tokens=42, reverse=42_000),
        dict(tokens=1, reverse=True), dict(tokens=True, reverse=1),
    ):
        yield _candidate(**change), 20_000, "unavailable"
    for raw in (0, -1, 2**64, 42.0, True, "42"):
        yield _candidate(tokens=raw, reverse=raw), 20_000, "unavailable"
        yield _candidate(back=raw), 20_000, "unavailable"
    for raw in (1, 2**64 - 1):
        yield _candidate(tokens=raw, reverse=raw), 20_000, "fails_95"
    yield _candidate(back=2**64 - 1), 20_000, "meets_95"
    yield _candidate(back=515_000), 30_000, "fails_95"
    yield _candidate(), 0, "unpriced"
    yield _candidate(impact_pct="1.01"), 20_000, "impact_veto"


def tests(classify) -> int:
    """Count individual calls, including strict checks against any grant of authority."""
    n = 0
    for packet, gas, verdict in _cases():
        n += 1
        expected = dict(coverage=verdict != "unavailable", verdict=verdict,
                        live_authority=False, verified_trades=0, executable=False)
        result = classify(packet, gas)
        if type(result) is not dict:
            raise AssertionError((n, "result type"))
        for key, value in expected.items():
            if type(result.get(key)) is not type(value) or result[key] != value:
                raise AssertionError((n, packet, gas, key, value, result.get(key)))
    return n
