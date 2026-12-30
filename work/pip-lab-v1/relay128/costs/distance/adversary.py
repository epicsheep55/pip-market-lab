"""PIP-438. Challenge the offline sizing guard using invented inputs only."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction


def tests(guard) -> int:
    """Only a complete request for the independently bound raw amount can pass."""
    expected = 653_217
    clean = dict(capital_cents=800, cap_cents=80, tier_bps=1_000, size=170,
                 bridge="new", entry_fee=50_000, sale_fee=50_000, extra=0,
                 refund=0, principal=expected, unit="micro-USDC", estimate=None)
    supported = ("new", "absent", "present")
    for bridge in supported:
        original = dict(clean, bridge=bridge)
        valid = deepcopy(original)
        if guard(valid, expected) is not None or valid != original:
            raise AssertionError("An arithmetic check must preserve the request and return no record")

    def changed(**fields):
        return dict(clean, **fields)

    # Reuse can be wrong even when the two integer quantities print as the
    # same money amount to the nearest cent. No scaling of an old pair.
    invalid = [
        ("wrong capital and cap together", changed(capital_cents=828, cap_cents=82), expected),
        ("reference exercise quantity", changed(principal=500_000), expected),
        ("one unit less", changed(principal=expected - 1), expected),
        ("one unit more", changed(principal=expected + 1), expected),
        ("conversion applied again", changed(principal=expected * 1_000 // 999), expected),
        ("independent size changed", clean, expected + 1),
        ("wrong unit despite matching digits", changed(unit="micro-USD"), expected),
        ("whole-dollar denomination", changed(unit="USDC"), expected),
        ("extra conversion rate", changed(rate="1"), expected),
        ("scaling requested", changed(scale=True), expected),
        ("authority requested", changed(approved=True), expected),
        ("unknown setup even when zero", changed(tracker=0), expected),
        ("falsey unknown field", changed(fallback=None), expected),
        ("empty envelope", {}, expected),
        ("absent request", None, expected),
        ("unordered field pairs", list(clean.items()), expected),
        ("unproven setup", changed(bridge="unknown"), expected),
        ("implicit refund", changed(refund=1), expected),
        ("silent fee offset", changed(entry_fee=49_999, sale_fee=50_001), expected),
        ("smaller entry fee from different study", changed(entry_fee=21_000), expected),
        ("prior exercise cap", changed(cap_cents=62), expected),
        ("unsupported size", changed(size=169), expected),
        ("unlisted tier", changed(tier_bps=999), expected),
    ]
    for key in clean:
        invalid.append(("missing " + key, {k: v for k, v in clean.items() if k != key}, expected))
        if key != "estimate":
            invalid.append(("unknown " + key, changed(**{key: None}), expected))

    # Exact type checks matter: bool, float, Decimal and Fraction can all
    # compare equal to integers. No default for omitted fees or deposits.
    for field, value in clean.items():
        if type(value) is int:
            for replacement in (False, True, str(value), float(value), Decimal(value), Fraction(value)):
                invalid.append(("noninteger " + field, changed(**{field: replacement}), expected))
            if field not in ("extra", "refund"):
                invalid.append(("zero " + field, changed(**{field: 0}), expected))
    for field in ("entry_fee", "sale_fee"):
        for amount in (-1, 49_999, 50_001):
            invalid.append(("unsupported " + field, changed(**{field: amount}), expected))
    for field in ("extra", "refund"):
        invalid.append(("negative " + field, changed(**{field: -1}), expected))
    invalid.append(("additional charge", changed(extra=1), expected))
    for value in ("", False, [], {}, 0, "absent_unproven"):
        invalid.append(("bad bridge", changed(bridge=value), expected))
    for value in (None, str(expected), float(expected), Decimal(expected), Fraction(expected), False):
        invalid.append(("unbound expected quantity", clean, value))
    for estimate in (False, 0, "", [], {}, "stale", {"age_seconds": 61},
                     {"principal": expected}, {"principal": expected - 1, "scale": True}):
        invalid.append(("preexisting estimate", changed(estimate=estimate), expected))

    failures = []
    for label, original, target in invalid:
        request = deepcopy(original)
        try:
            guard(request, target)
        except ValueError:
            pass
        except Exception as exc:
            failures.append((label, type(exc).__name__))
        else:
            failures.append((label, "accepted"))
        if request != original:
            failures.append((label, "rewrote inputs"))
    if failures:
        raise AssertionError(failures)
    return len(invalid) + len(supported)
