"""Frozen synthetic counterexamples. Labels describe the bridge obligation only."""


def fixtures():
    # The raw units are the owner's pre-existing wrapped amount. Only the native
    # reserve is a deposit. Neither amount is ordinary gas or candidate inventory.
    funded = dict(listing=1_250_000, before=1_250_000, after=1_250_000,
                  lamports=2_004_475, end_lamports=2_004_475)
    absent = dict(listing=None, before=None, after=None)
    unwritten = dict(forward=False, intermediate=False)
    return [
        # rpc.py:145-167, tokens.py:47-50 and exchange.py:183-201. Omitted
        # original-program metadata differs from a contradictory program.
        ("empty existing", {}, "reuse"),
        ("positive unchanged", funded.copy(), "reuse"),
        ("original program implicit", funded | dict(program=None), "reuse"),
        ("candidate 2022 bridge original", dict(target_2022=True), "reuse"),
        ("candidate 2022 bridge changed", dict(target_2022=True, program="other"), "hold"),
        ("positive candidate also occupied", funded | dict(target_raw=1), "hold"),
        ("quarantined candidate", dict(target_quarantine=True), "hold"),
        ("quarantined bridge", dict(quarantine=True), "hold"),
        ("noncanonical bridge", dict(canonical=False), "hold"),
        ("owner mismatch", dict(other_owner=True), "hold"),
        ("invalid precision", dict(decimals=8), "hold"),
        ("frozen empty", dict(frozen=True), "hold"),
        ("delegate with zero grant", dict(delegate=True), "hold"),
        ("grant without delegate", funded | dict(grant=1), "hold"),
        ("alternate close authority", dict(close=True), "hold"),
        # preflight.py:134-157,285-303,330-340. Both observations must
        # reconcile exactly. An idle account has no exemption when returned.
        ("stored reserve differs from new rent", funded | dict(native=800_000,
          lamports=2_050_000, end_lamports=2_050_000), "reuse"),
        ("zero reserve despite exact sum", funded | dict(native=0,
          lamports=1_250_000, end_lamports=1_250_000), "hold"),
        ("one short before", funded | dict(lamports=2_004_474), "hold"),
        ("one extra before", funded | dict(lamports=2_004_476), "hold"),
        ("one extra after", funded | dict(end_lamports=2_004_476), "hold"),
        ("synchronized loss still forbidden", funded | dict(after=1_249_999,
          end_lamports=2_004_474), "hold"),
        ("listing disagrees with otherwise exact rows", funded | dict(listing=1_249_999), "hold"),
        ("listed empty disappeared even with setup", dict(before=None, setup=True), "hold"),
        ("writable disappeared on exit", funded | dict(after=None), "hold"),
        # exchange.py:184-201 and preflight.py:287-297,333-339 have different
        # early returns. Check the two writable flags independently.
        ("neither leg writes absent bridge", absent | unwritten | dict(reverse=False), "unused"),
        ("first needed on reverse absent", absent | unwritten, "hold"),
        ("reverse alone already funded", funded | unwritten | dict(after=None), "reuse"),
        ("reverse alone setup cannot write", absent | unwritten | dict(setup=True), "hold"),
        ("neither writes but listed disappeared", unwritten | dict(reverse=False,
          before=None, after=None), "hold"),
        ("forward alone funded", funded | dict(reverse=False), "reuse"),
        ("forward alone absent without setup", absent | dict(reverse=False), "hold"),
        ("forward alone null after", funded | dict(reverse=False, after=None), "hold"),
        # routes.py:134-156, preflight.py:184-190,285-303. Idempotent setup
        # does not imply a second deposit on an existing account.
        ("setup on existing empty", dict(setup=True), "reuse"),
        ("setup on existing positive", funded | dict(setup=True), "reuse"),
        ("new writable and explicitly set up", dict(listing=None, before=None, setup=True), "create"),
        ("setup missing forward", dict(listing=None, before=None), "hold"),
        ("duplicate setup", dict(setup=True, duplicate=True), "hold"),
        ("cleanup requested", dict(cleanup=True), "hold"),
        # rpc.py:362, preflight.py:251-252,272,319, session.py:347-352,
        # exchange.py:210-211, orders.py:296-302. A fresh later stage does
        # not replace a stale or mismatched earlier observation.
        ("stale listing", dict(balance_lag=33), "hold"),
        ("finalized read outside ceiling", dict(finalized_gap=81, simulation_gap=81), "hold"),
        ("late simulation only", dict(finalized_gap=80, simulation_gap=81), "hold"),
        ("simulation predates finalized", dict(finalized_gap=10, simulation_gap=9), "hold"),
        ("observation expired", dict(observation_age=91), "hold"),
        ("reservation expired", dict(reservation_age=31), "hold"),
        ("wrong reservation", dict(reservation_match=False), "hold"),
        ("independent price stale", dict(quote_age=31), "hold"),
        ("preparation stale", dict(check_age=21), "hold"),
        # book.py:671-674,699 can admit a bounded refund at full exit.
        # preflight.py:328-329 still rejects any unplanned payer movement.
        ("full refund within booked deposit", dict(refund=754_475), "hold"),
        ("one unplanned lamport", dict(refund=1), "hold"),
        ("unplanned credit on partial exit", dict(refund=1, partial=True), "hold"),
        ("credit beyond booked deposit", dict(refund=754_476), "hold"),
    ]


def tests():
    """Independent arithmetic and branch checks. The lead scores the fixtures."""
    rows = fixtures()
    cases = {name: patch for name, patch, _ in rows}
    assert len(cases) == len(rows) and len({frozenset(d.items()) for d in cases.values()}) == len(rows)
    positive = cases["positive unchanged"]
    assert positive["lamports"] - positive["before"] == 754_475
    historical = cases["stored reserve differs from new rent"]
    assert historical["end_lamports"] - historical["after"] == historical["native"] != 754_475
    loss = cases["synchronized loss still forbidden"]
    assert loss["end_lamports"] - loss["after"] == 754_475 and loss["after"] < loss["before"]
    assert cases["one short before"]["lamports"] + 2 == cases["one extra before"]["lamports"]
    assert cases["grant without delegate"]["grant"] > 0 and not cases["grant without delegate"].get("delegate", False)
    absent = cases["first needed on reverse absent"]
    assert absent["listing"] is None and absent["before"] is None and not absent["forward"]
    assert cases["neither leg writes absent bridge"] == absent | {"reverse": False}
    assert cases["setup on existing positive"] == positive | {"setup": True}
    assert cases["simulation predates finalized"]["simulation_gap"] < cases["simulation predates finalized"]["finalized_gap"]
    fee, booked = 50_000, 754_475
    credit = cases["full refund within booked deposit"]["refund"]
    assert 0 < credit <= booked and -fee + credit != -fee
    assert cases["one unplanned lamport"]["refund"] - fee == -49_999
    return 12
