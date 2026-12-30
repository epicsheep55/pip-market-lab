"""Independent PIP-277 reproduction, Python 3.12 standard library only."""

from datetime import UTC, datetime
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE.parent / "Plan.md"
LOCK = {
    PROTOCOL: "1a6aac4b50ba107635387ae5c5ed356941dceb4ebfa2522864deab055cc26f2f",
    HERE / "Plan.md": "b8daa47b0aaa82151d09e966e4bd22ec334374efdb51562da8093d8723cecb86",
}

CHOICES = ("none", "P", "F", "R", "PF", "PR", "FR", "PFR")
SCENARIOS = ("base", "adverse", "adverseP", "adverseF", "adverseR")
QTY = (600, 1000, 2500, 5000)
FLAT = (Q(1),)
CYCLE = (Q(1), Q(4, 5), Q(6, 5))
SETUP = {"P": (250, 8), "F": (180, 12), "R": (300, 6)}
RUN = {"P": (45, 2), "F": (65, 3), "R": (60, 2)}
TIME = 40
LIMIT = 40
GOAL = 4000


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def write_once(name, content):
    path = HERE / name
    payload = (json.dumps(content, indent=2, sort_keys=True) + "\n").encode()
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(f"Existing evidence differs in {name}. Preserve and version it.")
    else:
        path.write_bytes(payload)
    return digest(path)


class Flow(NamedTuple):
    before: Q
    hours: Q

    @property
    def net(self):
        return self.before - TIME * self.hours


def operation(choice, scenario, volume, clock=FLAT, stressed=None):
    """Monthly receipts net of expenses and reserves, before pricing labor.

    Each ledger reflects an entire business. The prior return queue starts
    empty in both arms. Month 1 represents ordinary transactions plus setup.
    """
    active = set(choice).intersection("PFR")
    adverse = set("PFR" if scenario == "adverse" else scenario.removeprefix("adverse"))
    saved, damage = (1, Q("0.80")) if "P" in adverse else (3, Q("0.12"))
    fix, refused, lost_kept = ((Q(".08"), Q(".04"), Q(".03")) if "F" in adverse
                              else (Q(".20"), Q(".10"), Q(".005")))
    sold, displaced = ((Q(".40"), Q(".50")) if "R" in adverse
                       else (Q(".70"), Q(".15")))
    eligible = Q(".35")
    if stressed is not None:
        assert choice in ("P", "F", "R")
        assert 0 <= stressed <= 1
        if choice == "F":
            lost_kept = stressed
        elif choice == "R":
            displaced = stressed
        else:
            eligible = stressed

    refund_due, can_grade, aged = Q(0), False, Q(0)
    ledger = []
    for i in range(16):
        q = clock[i % len(clock)] * volume
        changes = active if i else set()
        fees = RUN if i else SETUP
        hours = Q(sum(fees[k][1] for k in active))
        receipts = Q(-sum(fees[k][0] for k in active))

        # Credit only settlements on the previous month's held units.
        resold = aged * sold
        receipts += resold * (36 - 9 - 2 - 3 - 2) + (aged - resold) * 6

        # This month's returns are tied to the previous shipment cohort.
        held = refund_due * Q(".60") if can_grade else Q(0)
        receipts -= refund_due * (60 + 8)
        receipts += (refund_due - held) * 6
        hours += held * 3 / 60

        # A declined order never attracts goods costs or a future refund.
        kept = Q(".88") * q
        returned = q - kept
        if "F" in changes:
            hours += q * Q(".15") * 90 / 3600
            kept = kept * (1 - lost_kept) + returned * fix
            returned *= 1 - fix - refused
        kept -= resold * displaced
        if kept < 0:
            raise ValueError("More displaced shipments than kept shipments")
        shipped = kept + returned
        receipts += shipped * (60 - 22 - 9 - 2)
        if "P" in changes:
            boxes = shipped * eligible
            receipts += boxes * (saved - Q(".30") - damage)
            hours += boxes * 30 / 3600
        ledger.append(Flow(receipts, hours))
        refund_due, can_grade, aged = returned, "R" in changes, held
    return tuple(ledger)


def change(choice, scenario, volume, clock=FLAT, stressed=None):
    test = operation(choice, scenario, volume, clock, stressed)
    ref = operation("none", "base", volume, clock)
    return tuple(Flow(a.before - b.before, a.hours - b.hours) for a, b in zip(test, ref))


def annual(path):
    return sum(a.net for a in path[:12])


def later(path):
    return min(a.net for a in path[12:])


def peak(path):
    return max(a.hours for a in path)


def first_true(ok):
    """Exact integer bisection. Caller has proved a positive slope."""
    if ok(0):
        return 0
    lo, hi = 0, 1
    while not ok(hi):
        lo, hi = hi, 2 * hi
        assert hi < 2**50, "Unexpected threshold scale"
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    assert ok(hi) and not ok(hi - 1)
    return hi


def bounds(choice, scenario, clock=FLAT):
    zero = change(choice, scenario, 0, clock)
    one = change(choice, scenario, 1, clock)
    def affine(n):
        return tuple(Flow(a.before + n * (b.before - a.before), a.hours + n * (b.hours - a.hours))
                     for a, b in zip(zero, one))
    for n in QTY:
        assert affine(n) == change(choice, scenario, n, clock)
    assert all(x.hours <= y.hours for x, y in zip(zero, one))
    assert all(x.net < GOAL for x in zero[12:]) and annual(zero) < 12 * GOAL
    assert peak(zero) <= LIMIT
    year_test = lambda x: annual(x) >= 12 * GOAL
    maturity_test = lambda x: later(x) >= GOAL
    overload = lambda x: peak(x) > LIMIT
    increasing = any(y.hours > x.hours for x, y in zip(zero, one))
    cap = first_true(lambda n: overload(affine(n))) - 1 if increasing else None
    growth = annual(one) > annual(zero)
    year = first_true(lambda n: year_test(affine(n))) if growth else None
    growth = all(y.net > x.net for x, y in zip(zero[12:], one[12:]))
    mature = first_true(lambda n: maturity_test(affine(n))) if growth else None
    required = None if year is None or mature is None else max(year, mature)
    if required is not None and cap is not None and required > cap:
        required = None
    # Rebuild the ledgers from scratch at exact neighboring volumes.
    for test, n in ((year_test, year), (maturity_test, mature),
                    (overload, None if cap is None else cap + 1)):
        if n is not None:
            assert test(change(choice, scenario, n, clock))
            assert not test(change(choice, scenario, n - 1, clock))
    if required is not None:
        p = change(choice, scenario, required, clock)
        assert year_test(p) and maturity_test(p) and not overload(p)
    return dict(year1MinOrders=year, matureMinOrders=mature,
                maxOrdersAt40h=cap, requiredOrders=required)


def metrics(p):
    return dict(year1Net=annual(p), year1BeforeTime=sum(a.before for a in p[:12]),
                year1Hours=sum(a.hours for a in p[:12]), matureNet=later(p),
                peakHours=peak(p), worstNet=min(a.net for a in p),
                losses=sum(a.net < 0 for a in p), hits=sum(a.net >= GOAL for a in p))


def build():
    rows = []
    schedules = {}
    for c, s in product(CHOICES, SCENARIOS):
        thresholds = bounds(c, s)
        for n in QTY:
            p = change(c, s, n)
            assert len(set(p[3:])) == 1
            schedules[c, s, n] = p
            rows.append(dict(offer=c, scenario=s, orders=n, **metrics(p), **thresholds))
    assert len(schedules) == len(rows) == 160
    assert all(x.net == x.hours == 0 for x in schedules["none", "base", 1000])
    return rows, schedules


def display(obj):
    if isinstance(obj, Q):
        return round(float(obj), 9)
    if isinstance(obj, list):
        return [display(x) for x in obj]
    if isinstance(obj, dict):
        return {k: display(v) for k, v in obj.items()}
    return obj


def challenge(schedules):
    fixed = {c: bounds(c, "base") for c in CHOICES}
    variable = {c: bounds(c, "base", CYCLE) for c in CHOICES}
    def rank(table):
        return sorted((c for c in table if table[c]["requiredOrders"] is not None),
                      key=lambda c: table[c]["requiredOrders"])
    winner = rank(fixed)[0]
    n = fixed[winner]["requiredOrders"]
    ranked = sorted("PFR", key=lambda c: annual(schedules[c, "base", 1000]), reverse=True)
    solo = ranked[0]
    residual = "PFR".replace(solo, "")
    effect = lambda r: later(change(solo, "base", 1000, stressed=r))
    slope = effect(Q(1)) - effect(Q(0))
    crossing = -effect(Q(0)) / slope
    point = Q(".01")
    stress = {"zeroNetRate": crossing, "changePerPercentagePoint": slope * point,
              "minimumRateNet": effect(Q(0)), "maximumRateNet": effect(Q(1))}
    if point <= crossing <= 1 - point:
        assert effect(crossing) == 0 and effect(crossing-point) * effect(crossing+point) < 0
        stress.update(belowOnePointNet=effect(crossing-point), aboveOnePointNet=effect(crossing+point))
    assert sum(CYCLE) == len(CYCLE)
    assert sum(CYCLE[i % 3] for i in range(12, 16)) == 4
    cyc = change(winner, "base", n, CYCLE)
    overlaps = {}
    for s in SCENARIOS:
        paths = {c: schedules[c, s, 1000] for c in CHOICES}
        overlaps[s] = {}
        for c in ("PF", "PR", "FR", "PFR"):
            overlaps[s][c] = dict(year1=annual(paths[c]) - sum(annual(paths[k]) for k in c),
                                  mature=later(paths[c]) - sum(later(paths[k]) for k in c))
    return {
        "baseThresholds": fixed,
        "baseRanking": rank(fixed),
        "seasonalThresholds": variable,
        "seasonalRanking": rank(variable),
        "lowestVolume": winner,
        "lowestVolumeOrders": n,
        "atOriginalFloorFlat": metrics(change(winner, "base", n)),
        "atOriginalFloorSeasonal": metrics(cyc),
        "seasonalMonths": [dict(month=i+1, volume=n*CYCLE[i%3], beforeTime=a.before, net=a.net,
                                 hours=a.hours) for i, a in enumerate(cyc)],
        "singleRankingAt1000": ranked,
        "removed": solo,
        "remainder": residual,
        "baseAt1000": {c: metrics(schedules[c, "base", 1000]) for c in CHOICES},
        "adverseAt1000": {c: metrics(schedules[c, "adverse", 1000]) for c in CHOICES},
        "soloStress": stress,
        "netInteractionsAt1000": overlaps,
    }


def main():
    assert sys.version_info[:2] == (3, 12) and __debug__
    assert all(digest(p) == h for p, h in LOCK.items())
    rows, schedules = build()
    findings = display(challenge(schedules))
    evidence = {
        "Estimates.json": write_once("Estimates.json", display(rows)),
        "Challenge.json": write_once("Challenge.json", findings),
        "reconstruct.py": digest(Path(__file__)),
        "Plan.md": digest(HERE / "Plan.md"),
        "../Plan.md": digest(PROTOCOL),
    }
    receipt = HERE / "Lock.json"
    if receipt.exists():
        assert json.loads(receipt.read_text(encoding="utf8"))["sha256"] == evidence
    else:
        write_once("Lock.json", {"sha256": evidence, "timeUTC": datetime.now(UTC).isoformat(),
                                 "python": sys.version.split()[0], "records": len(rows)})
    print(f"{len(rows)} locked estimates. Base ranking {findings['baseRanking']}.")
    print(f"Same annual orders, varying months {findings['seasonalRanking']}.")
    print(f"Best single change {findings['removed']}, sensitivity {findings['soloStress']}.")


if __name__ == "__main__":
    main()
