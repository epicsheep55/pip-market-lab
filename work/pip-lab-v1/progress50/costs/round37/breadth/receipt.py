"""Isolated native-balance predicates for a synthetic successful exit.

References below are static lines in entry_clock/boundary3/scratch/live.
No account balances, route eligibility, permitted exit signal, token quantity
or identity are established here. The same fee is assumed in each record.
"""


def evaluate(c):
    fee, rent, refund = c["fee"], c["rent"], c["refund"]
    held, partial = c["held"], c["partial"]
    if (any(type(x) is not int for x in (fee, rent, refund, held))
            or min(fee, rent, held) < 0 or type(partial) is not bool):
        return dict(preflight=False, orders=False, book_only=False)

    native = -fee - rent + refund
    # preflight.py 32-33, 299-314, 324-329. The simulated payer must pay
    # exactly the declared setup and fee. Token-side checks are separate.
    preflight = (1 <= fee <= 50_000 and rent <= 5_000_000
                 and native == -rent - fee)
    # orders.py 176-183, 200-210. This is the independent success equality
    # against the stored fee and rent, checked before applying the receipt.
    orders = native == -fee - rent

    # book.py 24-26, 247, 671-674, 693-707. A negative *net* recorded
    # rent requires a full exit and cannot exceed the lot's deposit.
    # A new charge could mask a credit here, but not at the two earlier gates.
    recorded = -native - fee
    book_only = (fee <= 1_000_000 and held < 2**64
                 and -5_000_000 <= recorded <= 5_000_000
                 and (recorded >= 0 or (not partial and -recorded <= held)))
    return dict(preflight=preflight, orders=orders, book_only=book_only)


def _funded_refresh(managed, observed):
    # book.py 462-468. Apply separately to native funds and stablecoin.
    return min(managed, observed)


def tests():
    base = dict(fee=50_000, rent=0, refund=0, held=754_475, partial=False)
    cases = (
        ("full sale, retained setup", {}, (True, True, True)),
        ("partial sale, new setup", dict(partial=True, rent=754_475), (True, True, True)),
        ("one lamport back", dict(refund=1), (False, False, True)),
        ("fee exactly offset", dict(refund=50_000), (False, False, True)),
        ("entire recorded deposit", dict(refund=754_475), (False, False, True)),
        ("one over deposit", dict(refund=754_476), (False, False, False)),
        ("no deposit", dict(held=0, refund=1), (False, False, False)),
        ("partial exit credit", dict(partial=True, refund=1), (False, False, False)),
        ("credit masks setup", dict(partial=True, rent=2, refund=1), (False, False, True)),
        ("recorded zero", dict(partial=True, rent=2, refund=2), (False, False, True)),
        ("recorded negative", dict(partial=True, rent=2, refund=3), (False, False, False)),
        ("net bounded at held", dict(rent=2, refund=754_477), (False, False, True)),
        ("negative bound", dict(held=5_000_001, refund=5_000_000), (False, False, True)),
        ("past negative bound", dict(held=5_000_001, refund=5_000_001), (False, False, False)),
        ("positive bound", dict(rent=5_000_000), (True, True, True)),
        ("past positive bound", dict(rent=5_000_001), (False, True, False)),
        ("fee above preflight cap", dict(fee=50_001), (False, True, True)),
        ("fee above book cap", dict(fee=1_000_001), (False, True, False)),
        ("noninteger credit", dict(refund=False), (False, False, False)),
    )
    for label, changes, expected in cases:
        result = evaluate(base | changes)
        got = (result["preflight"], result["orders"], result["book_only"])
        if got != expected or any(type(value) is not bool for value in got):
            raise AssertionError((label, expected, got))

    # teams/refund_test/README.md: a later external return could change owner
    # liquidity, but ordinary observation cannot enlarge an already funded book.
    # book.py 498-527: even an eligible manual gas reallocation retires at
    # least equal USDC value. $61.29/SOL at par gives 6,129 / 100,000
    # microdollars per lamport. Illustrate the ceiling using integers only.
    extra = 754_475
    retired = (extra * 6_129 + 99_999) // 100_000
    controls = {
        "outside return capped": _funded_refresh(10_000_000, 10_000_000 + extra) == 10_000_000,
        "outside debit retained": _funded_refresh(10_000_000, 9_950_000) == 9_950_000,
        "gas cannot add equity": (retired == 46_242 and
                                  (retired-1)*100_000 < extra*6_129 <= retired*100_000),
    }
    for label, ok in controls.items():
        if not ok:
            raise AssertionError(label)
    return len(cases) + len(controls)
