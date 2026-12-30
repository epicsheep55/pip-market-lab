"""Synthetic checks. Run with Python 3.12 -B -I -S test.py."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path

assert __debug__
api = run_path(str(Path(__file__).with_name("rule.py")))
check, totals = api["check"], api["totals"]
fees = dict(network=0, priority=0, setup=0, other=0)
base = dict(principal=500000, entry_fees=fees.copy(), rent=8000,
            sale_minimum=495000, exit_fees=fees.copy())
lam = dict(units=10000, denomination="lamports", micro_usdc=1200, included=False)
micro = dict(units=1400, denomination="micro_usdc", micro_usdc=1400, included=False)
passed = held = 0


def valid(t, entry=0, exit_fee=0):
    global passed
    saved = deepcopy(t)
    assert check(t) == ()
    assert totals(t) == dict(entry_fee=entry, rent=t["rent"],
                             debit=500000 + t["rent"] + entry, exit_fee=exit_fee,
                             net_minimum=t["sale_minimum"] - exit_fee)
    assert t == saved
    passed += 1


def invalid(t):
    global held
    why = check(t)
    assert type(why) is tuple and why and all(type(s) is str and s for s in why), t
    try:
        totals(t)
    except ValueError as exc:
        assert exc.args == (why,)
    else:
        raise AssertionError(t)
    held += 1


valid(base)
valid(dict(base, rent=0))
valid(dict(base, rent=10**30, sale_minimum=1, exit_fees=dict(fees, setup=17)), 0, 17)
valid(dict(base, entry_fees=dict(network=lam, priority=30, setup=4, other=micro),
           exit_fees=dict(network=4, priority=dict(lam, included=True), setup=5, other=11)),
      2634, 20)
for bad in (None, False, [], 1, {}, dict(base, refund=8000),
            dict(base, principal=499999), dict(base, sale_minimum=0)):
    invalid(bad)
for name in base:
    invalid({k: v for k, v in base.items() if k != name})
    for bad in (None, True, False, -1, "500000", 500000.0, [], {}):
        invalid({**base, name: bad})
for side in ("entry_fees", "exit_fees"):
    invalid({**base, side: dict(fees, refund=5)})
    for key in fees:
        def term(item):
            return {**base, side: {**fees, key: item}}

        invalid({**base, side: {k: v for k, v in fees.items() if k != key}})
        for item, charge in (
            (13, 13), (lam, 1200), (micro, 1400), (dict(micro, micro_usdc=None), 1400),
            (dict(micro, included=True), 0), (dict(lam, included=True), 0),
            (dict(lam, included=True, micro_usdc=None), 0),
            (dict(lam, units=0, micro_usdc=None), 0), (dict(lam, units=0, micro_usdc=0), 0)):
            valid(term(item), charge if side == "entry_fees" else 0,
                  charge if side == "exit_fees" else 0)
        for item in (None, False, True, -1, 1.0, [], {}, "1", dict(lam, extra=True),
                     dict(lam, micro_usdc=None), dict(lam, micro_usdc=0),
                     dict(lam, units=0), dict(micro, micro_usdc=1401),
                     dict(lam, denomination="sol"), dict(lam, included=None),
                     dict(lam, included=1), dict(lam, included="true"),
                     dict(lam, units=False), dict(lam, units=-1, included=True),
                     dict(lam, micro_usdc=1.0), dict(lam, micro_usdc=False)):
            invalid(term(item))
        for field in lam:
            invalid(term({k: v for k, v in lam.items() if k != field}))
print(f"{passed} accepted, {held} withheld, {passed + held} cases passed")
