"""Whole gross receipts that restore cash or cover trading costs, at fixed size."""

from fractions import Fraction
from math import ceil


def evaluate(c):
    """Value paid USDC conservatively, then round only the final receipt up."""
    debit_rate = max(Fraction(1), c["usdc"])
    proceeds_rate = min(Fraction(1), c["usdc"])
    lamport = c["sol"] / 1_000
    principal = c["principal"] * debit_rate
    expense = (c["entry"] + c["exit"]) * lamport
    locked = c["rent"] * lamport
    # Potential deposits cannot pay for another purchase until returned.
    return {
        "recover": ceil((principal + expense + locked) / proceeds_rate),
        "recover_low_sale": ceil(
            (principal + (c["entry"] + 21_000) * lamport + locked) / proceeds_rate
        ),
        "economic": ceil((principal + expense) / proceeds_rate),
        "expense": expense,
        "locked": locked,
    }


def _match(record, **expected):
    for key, value in expected.items():
        if key not in record or type(record[key]) is not type(value) or record[key] != value:
            raise ValueError("ledger control disagrees on " + key)


def control(returns):
    """Check seven archived synthetic balances from the supplied ledger, read only."""
    _match(returns, synthetic=True, live_authority=False, verified_trades=0, unit="micro-USDC")
    month = returns["month_boundary"]
    buy, sale, first, last = month["packet"]["events"]
    _match(buy, kind="buy", principal=500_000, rent=117_999)
    _match(sale, kind="sell", minimum=495_001)
    _match(first, kind="refund", amount=40_000)
    _match(last, kind="refund", amount=77_999)
    start, rent = 8_000_000, buy["rent"]
    entry_fee, exit_fee = sum(buy["fees"].values()), sum(sale["fees"].values())
    basis = buy["principal"] + entry_fee
    receipt = sale["minimum"] - exit_fee
    net = receipt - basis
    if (entry_fee, exit_fee, net, first["amount"] + last["amount"]) != (2001, 502, -7502, rent):
        raise ValueError("ledger fee or return mismatch")

    # Each tuple gives deposit, released amount, post-fee receipt (None if open).
    cases = {
        "open": (rent, 0, None),
        "no_deposit": (0, 0, receipt),
        "no_return": (rent, 0, receipt),
        "partial": (rent, first["amount"], receipt),
        "same_second": (rent, rent, receipt),
        "month_boundary": (rent, rent, receipt),
        "zero_net_proceeds": (rent, rent, 0),
    }
    for key, (deposit, released, proceeds) in cases.items():
        locked = deposit - released
        sold = proceeds is not None
        cash = start - basis - deposit + (proceeds if sold else 0) + released
        gain = proceeds - basis if sold else 0
        _match(returns["comparison"][key], cash=cash, reserved=locked, returned=released,
               held=bool(locked or not sold), fees=entry_fee + (exit_fee if sold else 0),
               sale_row_after=cash - released if sold else None, net=gain)
        if cash + locked + (0 if sold else basis) != start + gain:
            raise ValueError("open basis or returned rent counted twice")

    # The period ending before a release must still report the cash shortfall.
    before, after = month["months"]
    _match(before, opening_cash=start, purchases=basis+rent, sale_proceeds=receipt,
           refunds=0, closing_cash=start+net-rent, closing_refundable=rent)
    _match(after, opening_cash=start+net-rent, purchases=0, sale_proceeds=0,
           refunds=rent, closing_cash=start+net, closing_refundable=0)
    _match(month["result"], cash=start+net, net=net, reserved=0, returned=rent,
           fees=entry_fee+exit_fee, synthetic=True, live_authority=False, verified_trades=0)
    return len(cases)


def tests():
    """Hand-calculated cash and cost thresholds, independent of archived prices."""
    par = dict(principal=500_000, sol=Fraction(60), usdc=Fraction(1),
               rent=1_000_000, entry=50_000, exit=50_000)
    # Recover, conditional lower sale, economic, expensed fees, locked deposit.
    cases = (
        (par, (566_000, 564_260, 506_000, 6_000, 60_000)),
        (dict(par, entry=21_000, rent=0), (504_260, 502_520, 504_260, 4_260, 0)),
        (dict(par, entry=21_000, usdc=Fraction(101, 100)),
         (569_260, 567_520, 509_260, 4_260, 60_000)),
        (dict(par, usdc=Fraction(4, 5)), (707_500, 705_325, 632_500, 6_000, 60_000)),
        (dict(par, sol=Fraction(121, 2), entry=21_000, rent=1),
         (504_296, 502_542, 504_296, Fraction(8_591, 2), Fraction(121, 2_000))),
        (dict(par, sol=Fraction(121, 2), entry=21_000, rent=9),
         (504_297, 502_542, 504_296, Fraction(8_591, 2), Fraction(1_089, 2_000))),
    )
    keys = ("recover", "recover_low_sale", "economic", "expense", "locked")
    for c, expected in cases:
        result = evaluate(c)
        if tuple(result[k] for k in keys) != expected:
            raise AssertionError((c, expected, result))
        if any(type(result[k]) is not int for k in keys[:3]):
            raise AssertionError("gross threshold must be whole micro-USDC")
        if any(type(result[k]) is not Fraction for k in keys[3:]):
            raise AssertionError("expense and deposit must remain exact")
    return len(cases)
