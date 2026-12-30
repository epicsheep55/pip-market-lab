"""Fictional positions only. The production of this check requires no records."""
from copy import deepcopy
from json import dumps


T0 = 4_070_908_800_000_000  # invented dates in 2099
SEC = 1_000_000
SIZE = 500_000


def fixture(position=2, amount=SIZE):
    cycles = []
    for n in range(1, 13):
        screen = T0 + 90 * (n-1) * SEC
        cycles.append(dict(position=n, screen_us=screen, review_us=screen+6*SEC, rows=[]))
    cycle = cycles[position-1]
    screen = cycle["screen_us"]
    source = ("order", 74) if position in (1, 4, 6, 7, 9, 12) else ("build", 75)
    pair = dict(method=source[0], bps=source[1], amount=amount, event="pair", reason="ok",
                begin_us=screen+SEC, buy_us=screen+2*SEC, sale_us=screen+4_100_000,
                finish_us=screen+5*SEC, batch_us=4*SEC, pair_us=3*SEC,
                minimum=amount+1, exact_lot=True, checks_ok=True, fresh_now=True)
    cycle["rows"].append(dict(slot=1, coin=1, pool=2, amount=amount, selected=True,
                              preflight=True, started=False, attempt=pair))
    return dict(start_us=T0, until_us=T0+1800*SEC, cycles=cycles)


def proof(report):
    observations, failures = {}, []
    locked = dict(market=[1, 4], fresh_sales=[0, 100], credit_added=0,
                  verified_trades=0, live_authority=False)

    def check(name, packet, position=2, arm="B", amount=SIZE, status="success",
              reject=False, fresh=None):
        if name in observations:
            raise AssertionError("duplicate test")
        actual = {}
        try:
            response = report(deepcopy(packet))
            if reject:
                raise AssertionError("accepted invalid envelope")
            for k, required in locked.items():
                if dumps(response[k]) != dumps(required):
                    raise AssertionError("changed authority or score "+k)
            block = response["rounds"][(position-1)//4]
            selected = [g for g in block["groups"] if (g["amount"], g["arm"]) == (amount, arm)]
            if len(selected) != 1:
                raise AssertionError("group missing or duplicated")
            group = selected[0]
            expected = dict(assigned=int(status is not None),
                            availability=None if status is None else [int(status == "success"), 1],
                            counts={k:int(k == status) for k in ("success", "failure", "late", "missing")})
            if fresh is not None:
                expected["still_fresh"] = fresh
            actual = {k: group[k] for k in expected}
            if dumps(actual, sort_keys=True) != dumps(expected, sort_keys=True):
                raise AssertionError("denominator or category")
            items = group["decisions"]
            if len(items) != expected["assigned"]:
                raise AssertionError("decision count")
            if items and (items[0]["status"], items[0]["position"], items[0]["slot"]) != (status, position, 1):
                raise AssertionError("decision misattributed")
            if status == "success" and items[0]["gross_ratio"] != [amount+1, amount]:
                raise AssertionError("wrong original denominator")
            observations[name] = status or "unassigned"
        except ValueError as exc:
            if reject:
                observations[name] = "rejected"
                return
            failures.append(dict(name=name, error=str(exc), expected=status))
        except Exception as exc:
            failures.append(dict(name=name, error=str(exc), expected=status, actual=actual))

    def changed(**edits):
        packet = fixture()
        packet["cycles"][1]["rows"][0]["attempt"].update(edits)
        return packet

    check("build_diagnostic_only", fixture(), fresh=1)
    check("order_diagnostic_only", fixture(1), 1, "A")
    check("second_block_order", fixture(6), 6, "A")
    check("third_block_build", fixture(11), 11, "B")
    check("other_size_no_target", fixture(amount=820000), status=None)
    check("other_size_original_ratio", fixture(amount=820000), amount=820000)
    packet = fixture()
    packet["cycles"][1]["rows"][0]["attempt"] = None
    check("assigned_no_report", packet, status="missing")
    packet = fixture()
    packet["cycles"][2].update(screen_us=None, review_us=None, rows=None)
    check("earlier_success_survives_unknown_cycle", packet)
    packet = fixture()
    packet["cycles"][1].update(screen_us=None, review_us=None, rows=None)
    check("no_invented_assignment_for_unknown_cycle", packet, status=None)
    packet = fixture()
    packet["cycles"][1]["rows"][0]["selected"] = False
    check("unassigned_attempt", packet, reject=True)
    packet = fixture()
    packet["cycles"][0], packet["cycles"][1] = packet["cycles"][1], packet["cycles"][0]
    check("position_swap", packet, reject=True)

    screen = T0 + 90*SEC
    for label, edits in (
            ("method", dict(method="order")), ("tolerance", dict(bps=74)),
            ("both_replaced", dict(method="order", bps=74)),
            ("one_extra_unit", dict(amount=SIZE+1)), ("other_size", dict(amount=820000)),
            ("wrong_lot", dict(exact_lot=False)), ("negative_checks", dict(checks_ok=False)),
            ("queue_before_screen", dict(begin_us=screen-1)),
            ("sale_before_buy", dict(sale_us=screen+2*SEC-1)),
            ("finish_before_sale", dict(finish_us=screen+4_100_000-1)),
            ("finish_after_review", dict(finish_us=screen+6*SEC+1)),
            ("spacing_short_by_one", dict(sale_us=screen+4_100_000-1))):
        check(label, changed(**edits), status="failure")
    check("later_expiry_separate", changed(fresh_now=False), fresh=0)
    for name, field, bound, inclusive in (
            ("queue", "batch_us", 20*SEC, False), ("pair", "pair_us", 12*SEC, True)):
        last_good = bound if inclusive else bound-1
        check(name+"_elapsed_allowed", changed(**{field:last_good}))
        check(name+"_elapsed_late", changed(**{field:last_good+1}), status="late")
        for delta, result in ((0, "success"), (1, "late")):
            # Only the UTC duration changes at the boundary.
            if name == "queue":
                finish = screen+SEC+last_good+delta
                packet = changed(buy_us=screen+11*SEC, sale_us=screen+13_100_000,
                                 finish_us=finish, batch_us=last_good, pair_us=10*SEC-1)
            else:
                finish = screen+2*SEC+last_good+delta
                packet = changed(finish_us=finish, batch_us=13*SEC, pair_us=last_good)
            packet["cycles"][1]["review_us"] = finish+1
            check(name+"_wall_"+result, packet, status=result)
    for delta, result in ((0, "success"), (1, "late")):
        packet = fixture()
        packet["cycles"][1]["review_us"] = screen+62*SEC+delta
        check("review_"+result, packet, status=result)

    return dict(synthetic=True, checks=len(observations)+len(failures), passed=len(observations),
                failed=len(failures), first_failure=next(iter(failures), None), failures=failures,
                decision="Resolve discrepancies." if failures else "The fictional boundary cases match the fixed assignments.",
                disproof="An absent 50-cent assignment has no denominator. A missing assigned result has denominator one. No Build success grants credit.")
