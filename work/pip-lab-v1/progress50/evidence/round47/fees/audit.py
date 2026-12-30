"""Standalone check of one supplied same-lot economic summary, in micro-USDC at par.

The caller binds terms to the original quotes and independent expense evidence.
No authentication, current prices, refunds, trade decisions or permissions here.
"""

_TERMS = {"principal", "sale_minimum", "rent", "entry_fees", "exit_fees"}
_FEES = {"network", "priority", "setup", "other"}
_DETAILS = {"units", "denomination", "micro_usdc", "included"}


def _shape(value, fields, label):
    if type(value) is not dict or not all(type(k) is str for k in value) or value.keys() != fields:
        raise ValueError("Invalid fields for " + label)


def _natural(n):
    if type(n) is not int or n < 0:
        raise ValueError("Expected a nonnegative integer")
    return n


def _extra(charge):
    if type(charge) is int:
        return _natural(charge)
    _shape(charge, _DETAILS, "charge")
    quantity = _natural(charge["units"])
    currency, embedded, stated = charge["denomination"], charge["included"], charge["micro_usdc"]
    if type(embedded) is not bool or type(currency) is not str or currency not in ("micro_usdc", "lamports"):
        raise ValueError("Ambiguous denomination or inclusion")
    if stated is not None:
        _natural(stated)
        if bool(quantity) != bool(stated) or (currency == "micro_usdc" and stated != quantity):
            raise ValueError("Inconsistent valuation")
    if embedded or not quantity:
        return 0
    if currency == "micro_usdc":
        return quantity
    if stated is None:
        raise ValueError("Additional lamports have no supplied value")
    return stated


def _expenses(items):
    _shape(items, _FEES, "fee categories")
    return sum(_extra(item) for item in items.values())


def summarize(terms):
    """Both inequalities are inclusive. An adverse result is valid economic evidence."""
    _shape(terms, _TERMS, "terms")
    principal, sale, rent = (_natural(terms[k]) for k in ("principal", "sale_minimum", "rent"))
    if principal != 500_000 or sale == 0:
        raise ValueError("A 50-cent purchase and a positive gross sale minimum are required")
    entry = _expenses(terms["entry_fees"])
    exit_fee = _expenses(terms["exit_fees"])
    debit = principal + entry + rent
    credit = sale - exit_fee
    recovery = credit - entry
    required_sale = 475_000 + entry + exit_fee
    change = credit - debit
    return dict(principal=principal, sale_minimum=sale, entry_fee=entry, exit_fee=exit_fee,
                combined_fees=entry+exit_fee, rent=rent, debit=debit, net_minimum=credit,
                net_recovery=recovery, entry_room=620_000-debit, required_sale=required_sale,
                fee_room=sale-required_sale, change_excluding_rent=recovery-principal,
                cash_after_entry=8_000_000-debit, cash_after_pair_before_refund=8_000_000+change,
                cash_change=change, break_even_sale=debit+exit_fee,
                cap_met=debit<=620_000, recovery_met=20*recovery>=19*principal)


def verify(terms, claimed):
    """Reject changed, mistyped or partial claims. Success returns no approval."""
    expected = summarize(terms)
    _shape(claimed, expected.keys(), "economic summary")
    for field, value in expected.items():
        if type(claimed[field]) is not type(value) or claimed[field] != value:
            raise ValueError("Economic summary mismatch in " + field)


def example():
    """Invented exact boundaries. The pair would leave both a loss and locked rent."""
    return dict(principal=500_000, sale_minimum=495_000, rent=110_000,
                entry_fees=dict(network=9_000, priority=100, setup=500, other=400),
                exit_fees=dict(network=7_000, priority=2_000, setup=0, other=1_000))
