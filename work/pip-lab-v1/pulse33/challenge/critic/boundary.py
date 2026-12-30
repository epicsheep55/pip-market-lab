"""Fictional exact boundary examples, separate from the 48 account paths."""
from decimal import Decimal as D
from fractions import Fraction as F


def verify(protect, settle):
    start = D(100)
    calls = 0

    def check(policy, balance, high, locked, already, expected_high, expected_core, expected_stopped):
        nonlocal calls
        q, peak, core = map(D, (balance, high, locked))
        target = D(expected_high), D(expected_core), expected_stopped
        actual = protect(policy, start, q, peak, core, already)
        own_core, own_peak, trigger = settle(F(start), F(q), F(core), F(peak), policy)
        if actual != target or (own_peak, own_core, already or trigger) != target:
            raise AssertionError((policy, balance, actual, target))
        calls += 1

    # Two one-cent increases produce a locked cent even though flooring the
    # increments independently would produce zero.
    check("Guard", "100.01", "100", "0", False, "100.01", "0", False)
    check("Guard", "100.02", "100.01", "0", False, "100.02", "0.01", False)
    check("Guard", "120.02", "100.02", "0.01", False, "120.02", "10.01", False)
    check("Guard", "110", "120.02", "10.01", False, "120.02", "10.01", False)
    check("Guard", "120.02", "120.02", "10.01", False, "120.02", "10.01", False)
    check("Guard", "120.039999", "120.02", "10.01", False, "120.039999", "10.01", False)
    check("Guard", "120.04", "120.039999", "10.01", False, "120.04", "10.02", False)
    # 80% of 120.02 = 96.016, deliberately between whole cents.
    check("Guard", "96.016001", "120.02", "10.01", False, "120.02", "10.01", False)
    check("Guard", "96.016", "120.02", "10.01", False, "120.02", "10.01", True)
    check("Guard", "96.015999", "120.02", "10.01", False, "120.02", "10.01", True)
    check("Guard", "120.02", "120.02", "10.01", True, "120.02", "10.01", True)
    check("Lock", "96.016", "120.02", "10.01", False, "120.02", "10.01", False)
    check("Stop", "96.016", "120.02", "0", False, "120.02", "0", True)
    check("Monthly", "96.016", "120.02", "0", False, "120.02", "0", False)
    for fn, args in ((protect, ("Guard", start, D(9), D("120.02"), D("10.01"), False)),
                     (settle, (F(start), F(9), F("10.01"), F("120.02"), "Guard"))):
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError("reserve invasion accepted")
    return {"settlement_checks": calls, "reserve_invasion_refusals": 2, "synthetic_only": True,
            "peak": "120.02", "core": "10.01", "stop_at": "96.016", "continues_at": "96.016001"}
