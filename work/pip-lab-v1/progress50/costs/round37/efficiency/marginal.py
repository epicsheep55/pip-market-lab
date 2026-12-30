"""Incremental cash recovery at an unchanged principal, with no closure credit.

Without means bridge=0 (no new bridge debit). With means bridge=1 (new debit).
See teams/refund_test/README.md for the retained balance and teams/setup_once/
README.md for the separate first-use comparison. The latter's example of a
prior fee is not assumed here. This is only the best-mark opening condition.
"""
from fractions import Fraction
from itertools import product
from math import ceil


_KEY = ("capital_cents", "tier_bps", "size", "entry")
_BRIDGE = 754475


def _require(ok, label):
    if not ok:
        raise ValueError(label)


def _pair(report, a, b):
    _require(a["bridge"] == 0 and b["bridge"] == 1, "bridge order")
    _require(all(a[k] == b[k] for k in _KEY + ("principal",)), "pair mismatch")
    destination = 2575 * (128 + a["size"])
    _require(a["rent"] == destination and b["rent"] == destination + _BRIDGE,
             "bridge or destination counted incorrectly")
    unit = Fraction(report["sol"]) / 1000
    rate = Fraction(report["usdc"])
    _require(unit > 0 and rate > 0 and report["exit_lamports"] == 50000, "rates or sale fee")
    proceeds = min(rate, Fraction(1))
    debit = a["principal"] * max(rate, Fraction(1))
    exit_cost = report["exit_lamports"] * unit
    entry_cost = a["entry"] * unit
    mark = Fraction(97, 100) * a["principal"] * proceeds
    amounts = []
    for row in (a, b):
        locked = row["rent"] * unit
        cost = debit + entry_cost + locked
        margin = mark - exit_cost - Fraction(17, 20) * cost
        needed = ceil((cost + exit_cost) / proceeds)
        _require(Fraction(row["locked"]) == locked, "deposit reconciliation")
        _require(Fraction(row["expense"]) == entry_cost + exit_cost, "fee reconciliation")
        _require(row["recover"] == needed, "cash restitution")
        _require(Fraction(row["margin"]) == margin and row["at9700"] is (margin > 0),
                 "strict opening mark")
        amounts.append((cost + exit_cost, needed, margin > 0))
    (without, need0, room0), (with_new, need1, room1) = amounts
    avoided = (b["rent"] - a["rent"]) * unit
    # A prior deposit from this same cash pool is still unavailable. Add it
    # once to the lower debit, then round the gross proceeds only once.
    prior_total = without + avoided
    same_needed = ceil(prior_total / proceeds)
    _require(prior_total == with_new and same_needed == need1, "prior deposit reconciliation")
    return {
        **{k: a[k] for k in _KEY + ("principal",)},
        "avoid_lamports": b["rent"] - a["rent"],
        "avoid_microdollars": avoided,
        "saved_gross": need1 - need0,
        "needed_without": need0, "needed_with": need1,
        "room_without": room0, "room_with": room1,
        "same_capital_saving": need1 - same_needed,
    }


def compare(report):
    indexed = {}
    for row in report["rows"]:
        key = tuple(row[k] for k in _KEY + ("bridge",))
        _require(all(type(x) is int for x in key) and key not in indexed, "invalid or duplicate case")
        indexed[key] = row
    keys = list(product((800, 828), (500, 750, 1000), (165, 170), (21000, 50000)))
    _require(set(indexed) == {k + (s,) for k in keys for s in (0, 1)}, "incomplete case grid")
    return [_pair(report, indexed[k + (0,)], indexed[k + (1,)]) for k in keys]


def tests():
    # Synthetic $60 parity example. The retained 45,268.5 microdollars
    # cross the whole gross sale increment differently on the two sides.
    report = dict(sol="60", usdc="1", exit_lamports=50000)
    base = dict(capital_cents=800, tier_bps=750, size=165, entry=50000,
                principal=500000, expense="6000")
    a = dict(base, bridge=0, rent=754475, locked="45268.5", recover=551269,
             margin="15971.775", at9700=True)
    b = dict(base, bridge=1, rent=1508950, locked="90537", recover=596537,
             margin="-22506.45", at9700=False)
    output = _pair(report, a, b)
    checks = [
        output["avoid_lamports"] == 754475,
        output["avoid_microdollars"] == Fraction(90537, 2),
        output["needed_without"] == 551269 and output["needed_with"] == 596537,
        output["saved_gross"] == 45268,
        output["room_without"] and not output["room_with"],
        output["same_capital_saving"] == 0,
    ]
    for change in (dict(principal=500001), dict(rent=2263425), dict(recover=551269),
                   dict(expense="9000"), dict(locked="0"), dict(at9700=True)):
        try:
            _pair(report, a, dict(b, **change))
        except ValueError:
            checks.append(True)
        else:
            raise AssertionError(("accepted contradictory pair", change))
    for rows in ([a, b], [a, a]):
        try:
            compare(dict(report, rows=rows))
        except ValueError:
            checks.append(True)
        else:
            raise AssertionError("accepted incomplete or duplicated grid")
    for number, passed in enumerate(checks, 1):
        if not passed:
            raise AssertionError(("paired deposit comparison", number))
    return len(checks)
