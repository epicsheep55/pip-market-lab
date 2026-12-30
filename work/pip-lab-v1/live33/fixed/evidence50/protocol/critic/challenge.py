"""Hand-constructed counterexample. No reader, price, live approval or scoring input."""
from collections import Counter
from fractions import Fraction


SCHEDULE = "ABBA" + "BAAB" + "ABBA"
METHODS = {"A": ("Order", 74), "B": ("Build", 75)}
OUTCOMES = ("success", "failure", "late", "missing")


def assignments():
    # The size is fixed before learning any result. There is one invented
    # comparable case in each position. Slots 11 and 12 have only an 82¢ case.
    for slot, arm in enumerate(SCHEDULE, 1):
        yield slot, arm, 50 if slot <= 10 else 82


def tabulate(assigned, results):
    # Missing means a known assigned case with no report. No 50¢ assignment
    # exists for an 82¢ case. Neither category changes the next cycle's arm.
    plan, observed, counts = {}, {}, {}
    for slot, arm, cents in assigned:
        if not 1 <= slot <= len(SCHEDULE) or arm != SCHEDULE[slot-1]:
            raise ValueError("shifted schedule")
        if slot in plan:
            raise ValueError("duplicate case")
        plan[slot] = arm, cents
    for slot, method, bps, result in results:
        if slot not in plan or slot in observed or result not in OUTCOMES[:3]:
            raise ValueError("unassigned, duplicate or unknown result")
        # A foreign success is a failure of the assigned method. It is
        # never a second opportunity for whichever method was substituted.
        observed[slot] = result if (method, bps) == METHODS[plan[slot][0]] else "failure"
    for slot, group in plan.items():
        counts.setdefault(group, Counter())[observed.get(slot, "missing")] += 1
    return counts


def rate(count, completed_only=False):
    denominator = (count["success"] + count["failure"]) if completed_only else sum(count.values())
    return Fraction(count["success"], denominator) if denominator else None


def proof():
    plan = list(assignments())
    # A successes 1, 4, 7. A failure 9. At 6 a foreign Build success
    # cannot replace the assigned Order. B successes 2, 3. B late 5, 8.
    # Position 10 was assigned 50¢ but its result is deliberately absent.
    reports = [(slot, *METHODS["B" if slot == 6 else arm],
                "late" if slot in (5, 8) else "failure" if slot in (9, 12) else "success")
               for slot, arm, _ in plan if slot != 10]
    counts = tabulate(plan, reports)
    a, b = (counts[arm, 50] for arm in "AB")
    checks = {}
    checks["blocks"] = Counter(SCHEDULE) == {"A": 6, "B": 6}
    checks["unique_cases"] = sum(sum(c.values()) for c in counts.values()) == 12
    checks["A_50"] = a == Counter(success=3, failure=2)
    checks["B_50"] = b == Counter(success=2, late=2, missing=1)
    checks["reversed_ranking"] = (rate(a) > rate(b) and rate(a, True) < rate(b, True))
    checks["misleading_pool"] = rate(a+counts["A", 82]) == rate(b+counts["B", 82]) == Fraction(1, 2)
    checks["no_50"] = rate(tabulate(plan[10:], reports[-2:]).get(("B", 50), Counter())) is None
    checks["all_missing"] = rate(tabulate([plan[9]], [])[("B", 50)]) == 0
    for name, rows, seen in (("repeat_result", plan, reports + reports[:1]),
                             ("repeat_assignment", plan + plan[:1], reports)):
        try:
            tabulate(rows, seen)
        except ValueError:
            checks[name] = True
        else:
            checks[name] = False
    # Change only the request tolerance. The apparent success must be lost.
    changed = [(1, "Order", 75, "success")] + reports[1:]
    checks["wrong_bps"] = tabulate(plan, changed)[("A", 50)] == Counter(success=2, failure=3)
    checks["foreign_method"] = tabulate([plan[5]], [reports[5]]) == {("A", 50): Counter(failure=1)}
    # Even if the favorable risk subset were just the two prompt Build cases,
    # its conditional rate would describe those two cases only.
    chosen = {2, 3}
    favorable = tabulate([x for x in plan if x[0] in chosen],
                         [x for x in reports if x[0] in chosen])
    checks["selected_risk_only"] = rate(favorable["B", 50]) == 1 and rate(b) == Fraction(2, 5)
    # Test necessary conditions as sets of fictional facts, never grant credit.
    market = {"original_order_checked", "eligible_market", "independent_market_review"}
    pair = market | {"same_case", "Order74", "exact_50", "independent_pair_review"}
    good = {"favorable_price", "favorable_risk"}
    build = market | {"same_case", "Build75", "exact_50", "independent_pair_review"}
    checks["price_and_risk_only"] = not market.issubset(good)
    checks["market_without_legacy_pair"] = market.issubset(build) and pair - build == {"Order74"}
    checks["order_without_review"] = not pair.issubset(pair - {"independent_pair_review"})
    checks["order_wrong_size"] = not pair.issubset((pair - {"exact_50"}) | {"exact_82"})
    if not all(checks.values()):
        raise AssertionError([name for name, ok in checks.items() if not ok])
    # These labels describe missing prerequisites, never hypothetical votes
    # counted as official decisions. Even successful diagnostics remain synthetic.
    return dict(checks=len(checks), synthetic=True, positions=SCHEDULE,
                counts={arm+str(size): {k: c[k] for k in OUTCOMES}
                        for (arm, size), c in sorted(counts.items())},
                all_assigned_50={"A": "3/5", "B": "2/5"},
                misleading_completed_only_50={"A": "3/5", "B": "2/2"},
                selected_favorable_B={"rate": "2/2", "assigned": "2/5", "official_approvals": 0},
                misleading_pooled={"A": "3/6", "B": "3/6"},
                no_50="undefined", missing_assigned_50="0/1",
                decision="Count by assigned method and original size. Keep late and missing in the denominator.",
                disproof="Dropping two late and one missing Build result turns 2/5 into 2/2 and reverses the ranking. Pooling 82¢ cases hides the gap.",
                boundary="A good price alone or favorable votes alone cannot establish 2/4. That requires independent review of the first eligible original market. Even with that market retained, a Build 75 pair cannot satisfy the original same-case Order 74 pair and independent review for 3/4.",
                next_test="Check the original assignment and both retained legs before selecting successful cases. Report zero opportunities separately from a missing result.",
                credit_added=0, verified_trades=0, live_authority=False)
