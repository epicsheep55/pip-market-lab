"""PIP-410 independent synthetic tests. No archive or transaction input."""
from copy import deepcopy


def tests(audit):
    # Invented events straddle a leap-day boundary. Sequence values need not
    # be consecutive, including when two attempts share the same second.
    blocked = dict(id="A", at="2024-02-29T23:59:59Z", sequence=0, side="sell",
                   submitted=False, outcome="veto", fee_micro=0, units=0,
                   principal_micro=0, evidence="test-A")
    cancelled = dict(blocked, id="B", sequence=4, side="buy", submitted=True,
                     outcome="cancelled", evidence="test-B")
    first = dict(cancelled, id="C", sequence=8, at="2024-03-01T00:00:00Z",
                 outcome="failed", fee_micro=37, evidence="test-C")
    second = dict(first, id="D", sequence=9, side="sell", fee_micro=63, evidence="test-D")
    free = dict(second, id="E", sequence=12, fee_micro=0, evidence="test-E")
    mixed = [blocked, cancelled, first, second, free]
    good = (
        ("empty archive", [], {}, 8_000_000, 0, 0),
        ("free events without funds", [blocked, cancelled, free], {"opening_micro": 0}, 0, 0, 0),
        ("documented free unsent cancellation", [dict(cancelled, submitted=False)], {}, 8_000_000, 0, 0),
        ("default opening", [first], {}, 7_999_963, 1, 37),
        ("sale-side fee", [second], {"opening_micro": 64}, 1, 1, 63),
        ("same second exact exhaustion", mixed, {"opening_micro": 100}, 0, 2, 100),
        ("free failure between paid failures", [first, dict(second, fee_micro=0),
                                                dict(free, fee_micro=2)], {"opening_micro": 41},
         2, 2, 39),
    )
    for name, events, options, available, charged, paid in good:
        before = deepcopy(events)
        result = audit(events, **options)
        if result != dict(cash_micro=available, charged=charged, paid_micro=paid):
            raise AssertionError((name, result))
        if type(result) is not dict or not all(type(n) is int for n in result.values()):
            raise AssertionError((name, "noninteger outcome"))
        if events != before:
            raise AssertionError((name, "changed original observations"))

    bad = [
        ("unknown opening", [], None),
        ("boolean opening", [], True),
        ("negative opening", [], -1),
        ("fractional opening", [], 1.5),
        ("one unit short on the first payment", [first], 36),
        ("one unit short in aggregate", mixed, 99),
        ("record instead of list", first, 100),
        ("tuple instead of list", (first,), 100),
        ("missing array", None, 100),
        ("non-record after a valid debit", [first, None], 100),
        ("duplicate identity at a later time", [blocked, dict(first, id="A")], 100),
        ("renamed debit with prior evidence", [first, dict(second, evidence="test-C")], 100),
        ("prior cancellation evidence reused", [cancelled, dict(first, evidence="test-B")], 100),
        ("duplicate sequence at a later time", [cancelled, dict(first, sequence=4)], 100),
        ("backward sequence despite later clock", [cancelled, dict(first, sequence=3)], 100),
        ("backward time despite sequence", [first, dict(second, at=blocked["at"])], 100),
        ("duplicate payment", [first, first], 100),
        ("cancelled for a price", [dict(cancelled, fee_micro=1)], 100),
        ("cancelled but charge unknown", [dict(cancelled, fee_micro=None)], 100),
        ("cancellation missing submission status", [dict(cancelled, submitted=None)], 100),
        ("submitted veto", [dict(blocked, submitted=True)], 100),
        ("veto with a charge", [dict(blocked, fee_micro=1)], 100),
        ("veto without explicit zero", [dict(blocked, fee_micro=None)], 100),
        ("free failure not submitted", [dict(free, submitted=False)], 100),
        ("missing sale quantity", [dict(second, units=None)], 100),
        ("unexplained extra field", [dict(first, debit=37)], 100),
    ]
    for field in first:
        bad.append(("missing " + field, [{k: v for k, v in first.items() if k != field}], 100))
    invalid = {
        "id": (None, "", "  ", " A", "C ", 1),
        "evidence": (None, "", "  ", " test-C", "test-C ", 0),
        "at": (None, "2023-02-29T00:00:00Z", "2024-03-01T24:00:00Z",
               "2024-03-01T00:00:00.0Z", "2024-03-01T00:00:00+00:00",
               "2024-3-1T00:00:00Z", "2024-03-01T00:00:00", "2024-03-01T00:00:60Z"),
        "sequence": (None, False, 1.0, -1, "8"),
        "side": (None, "BUY", "liquidate", []),
        "submitted": (0, 1, "true", None, False),
        "outcome": ("", None, "pending", "rejected", "partial", "FAILED", []),
        "fee_micro": (None, False, True, -1, "37", 37.0),
        "units": (1, -1, False, "0", 0.0),
        "principal_micro": (1, -1, False, None, "0", 0.0),
    }
    for field, values in invalid.items():
        for value in values:
            bad.append((f"invalid {field} {value!r}", [dict(first, **{field: value})], 100))
    failures = []
    for name, events, amount in bad:
        before = deepcopy(events)
        try:
            audit(events, opening_micro=amount)
        except ValueError:
            pass
        except Exception as exc:
            failures.append((name, type(exc).__name__))
        else:
            failures.append((name, "accepted"))
        if events != before:
            failures.append((name, "changed original observations"))
    if failures:
        raise AssertionError(failures)
    return len(good) + len(bad)
