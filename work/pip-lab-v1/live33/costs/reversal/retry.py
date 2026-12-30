"""Synthetic necessary conditions for considering a single alternate quote.

Static source: data/entry_quotes.py:22-24,56-61,263-274,322-353 and
core/models.py:21. The caller must explicitly supply an already rejected
order-side bridge mismatch. A token, venue, denomination or apparent detour
alone never establishes that exception. The preview path returns separately.

This does not validate a response, model routing, issue a request or authorize
an order. Provider errors, throttling, malformed replies, other refusals and
unknown evidence cannot establish this exception. A true value only means
that the specified retry guards would allow consideration of another attempt.
"""


def _whole(n, maximum):
    return type(n) is int and 0 <= n <= maximum


def could_consider(*, trigger, leg, minimum, impact_ppm, wait_ms, remaining_ms,
                   alternate, blocked_ms, entry_raw=None, gas_micro=None,
                   entry_age_ms=None, entry_impact_ppm=None):
    """Use exact synthetic integer units. 10,000 ppm is 1% impact.

    wait_ms is max(0, due - now), remaining_ms is deadline - now. blocked_ms
    is max(0, next_alternate - now) for this client. A previous alternate sets
    a 20-second block. An alternate request cannot itself be retried.
    The entry minimum is raw tokens. The return minimum is raw USDC.
    """
    if trigger != "order_bridge_mismatch" or leg not in ("entry", "exit"):
        return False
    if (alternate is not False or not _whole(blocked_ms, 0)
            or not _whole(impact_ppm, 10_000)
            or not _whole(minimum, 2**64 - 1) or not minimum
            or not _whole(wait_ms, 20_000) or not _whole(remaining_ms, 20_000)):
        return False
    # The entry still needs a new purchase quote and a return quote.
    if wait_ms + (9_000 if leg == "entry" else 4_500) > remaining_ms:
        return False
    if leg == "entry":
        return True
    if (not _whole(entry_raw, 1_000_000) or not entry_raw
            or not _whole(gas_micro, 100_000) or not _whole(entry_impact_ppm, 10_000)
            or not _whole(entry_age_ms, 12_000 - wait_ms - 4_500)):
        return False
    # The rejected return must already cover 95% of the nominal principal
    # plus two assumed per-leg gas charges. No deposit enters this test.
    return 100 * minimum >= 95 * entry_raw + 200 * gas_micro


def _fixture(leg, minimum, gas=None, **changes):
    row = dict(trigger="order_bridge_mismatch", leg=leg, minimum=minimum,
               impact_ppm=10_000, wait_ms=2_100, remaining_ms=11_100,
               alternate=False, blocked_ms=0)
    if leg == "exit":
        row.update(entry_raw=500_000, gas_micro=gas, entry_age_ms=5_400, entry_impact_ppm=10_000)
    return could_consider(**dict(row, **changes))


def example():
    return {
        "meaning": "Synthetic order bridge mismatch only. Could another attempt be considered?",
        "entry_minimum_one_token_unit": _fixture("entry", 1),
        "exit_gas_20000_min_514999": _fixture("exit", 514_999, 20_000),
        "exit_gas_20000_min_515000": _fixture("exit", 515_000, 20_000),
        "exit_gas_30000_min_534999": _fixture("exit", 534_999, 30_000),
        "exit_gas_30000_min_535000": _fixture("exit", 535_000, 30_000),
    }


def tests():
    checks = [
        (_fixture("entry", 1), True),
        (_fixture("entry", 1, remaining_ms=11_099), False),
        (_fixture("entry", 1, wait_ms=0, remaining_ms=9_000), True),
        (_fixture("entry", 1, wait_ms=0, remaining_ms=8_999), False),
        (_fixture("entry", 0), False),
        (_fixture("exit", 1, 20_000), False),
    ]
    for gas, floor in ((20_000, 515_000), (30_000, 535_000)):
        for delta in (-1, 0, 1):
            checks.append((_fixture("exit", floor + delta, gas), delta >= 0))
    for leg in ("entry", "exit"):
        for changes in (
            dict(trigger="preview_bridge_mismatch"), dict(trigger="provider_error"),
            dict(trigger="rate_limit"), dict(trigger="invalid_response"), dict(trigger=None),
            dict(alternate=True), dict(alternate=0), dict(blocked_ms=1),
            dict(blocked_ms=20_000), dict(impact_ppm=10_001), dict(impact_ppm=None),
            dict(wait_ms=-1), dict(remaining_ms=None),
        ):
            checks.append((_fixture(leg, 535_000, 30_000, **changes), False))
    for changes, expected in (
        (dict(remaining_ms=6_600), True), (dict(remaining_ms=6_599), False),
        (dict(entry_age_ms=5_401), False), (dict(entry_age_ms=-1), False),
        (dict(entry_age_ms=7_500, wait_ms=0), True),
        (dict(entry_age_ms=7_501, wait_ms=0), False),
        (dict(entry_impact_ppm=10_001), False), (dict(entry_impact_ppm=None), False),
        (dict(entry_raw=500_001), False), (dict(entry_raw=True), False),
        (dict(gas_micro=30_001), False), (dict(gas_micro=None), False),
        (dict(gas_micro=False), False), (dict(gas_micro=100_001), False),
        (dict(gas_micro=0), True),
    ):
        checks.append((_fixture("exit", 535_000, 30_000, **changes), expected))
    for i, (actual, expected) in enumerate(checks):
        assert actual is expected, i
    return len(checks)
