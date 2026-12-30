"""Assumption-only route B. Integer USD cents, integer hours, no I/O."""

START, TARGET, WAGE = 800, 400_000, 2_500
PARTNERS, MONTHS, DELAY = 4, 12, 2
SETUP, ADMIN, SERVICE, CAP = 36, 20, 12, 112
LIFT = 800_000


def _aggregate(net_sales):
    # Artificial, equally exposed windows. Costs follow refunds here.
    refunds = 400_000
    assert net_sales % 4 == 0
    return dict(exposures=1000, billed=net_sales + refunds,
                refunds=refunds, variable_costs=net_sales * 3 // 4)


def _fixture(lift):
    return [_aggregate(x) for x in (16_000_000, 16_000_000 + 800_000 + 4 * lift,
                                    16_000_000, 16_800_000)]


def measure(test_pre, test_post, control_pre, control_post):
    """Difference in changes in realized contribution at matched exposure."""
    groups = test_pre, test_post, control_pre, control_post
    for row in groups:
        if (type(row) is not dict or set(row) != {"exposures", "billed", "refunds", "variable_costs"}
                or any(type(v) is not int or v < 0 for v in row.values())
                or row["refunds"] > row["billed"] or not row["exposures"]):
            raise ValueError("Invalid aggregate")
    if len({r["exposures"] for r in groups}) != 1:
        raise ValueError("Exposure mismatch")
    a, b, c, d = [r["billed"] - r["refunds"] - r["variable_costs"] for r in groups]
    return (b - a) - (d - c)


def _payment(contribution):
    """Round each positive share and its fee half up to the cent."""
    share = (max(contribution, 0) * 15 + 50) // 100
    if not share:
        return 0
    return max(0, share - (share * 9 + 50) // 100 - 50)


def _minimum(goal, payers, settlements=1):
    def received(amount):
        return _payment(amount) * payers * settlements

    low, high = 0, 1
    while received(high) < goal:
        high *= 2
    while high > low + 1:
        mid = (high + low) // 2
        if received(mid) < goal:
            low = mid
        else:
            high = mid
    whole = (high + 99) // 100 * 100
    assert received(high - 1) < goal <= received(high)
    assert received(whole - 100) < goal <= received(whole)
    return dict(min_cents=high, whole_cents=whole, payers=payers, settlements=settlements,
                net_sales_each_25pct=whole * 4, net_sales_all_25pct=whole * 4 * payers,
                proceeds_at_whole=received(whole), proceeds_one_dollar_less=received(whole - 100))


def _scenario(*, nonpay=False, drift=0, lift=LIFT, zero_month=None):
    # Work and nonpayment are independent. No sales or admin hours after M12.
    payers = PARTNERS - int(nonpay)
    receipts = [0] * (MONTHS + DELAY)
    hours = [0] * len(receipts)
    contributions = []
    for m in range(1, MONTHS + 1):
        h = ADMIN + SERVICE * PARTNERS + (SETUP if m == 1 else 0)
        assert h <= CAP
        hours[m - 1] = h
        observed_model = measure(*_fixture(0 if m == zero_month else lift))
        recognized = max(0, observed_model - drift)
        contributions.append(recognized * PARTNERS)
        receipts[m - 1 + DELAY] = payers * _payment(recognized)
    cash = START
    first_miss = None
    for m, received in enumerate(receipts[:MONTHS], 1):
        cash += received
        if cash - TARGET < START:
            first_miss = m
            break  # A failure ends this independent withdrawal test.
        cash -= TARGET
    first_year, tail = sum(receipts[:MONTHS]), sum(receipts[MONTHS:])
    time_cost = WAGE * sum(hours)
    assert min(receipts) >= 0 and sum(hours) == 852 and hours[:2] == [104, 68]
    assert first_miss == 1 and receipts[:2] == [0, 0] and hours[MONTHS:] == [0, 0]
    return dict(monthly_cents=receipts, hours=hours, measured_after_drift_all=contributions,
                m3=receipts[2], m3_after_time=receipts[2] - WAGE * hours[2],
                first_year=first_year, first_year_after_time=first_year - time_cost,
                shortfall_48000=max(0, MONTHS*TARGET-first_year), tail=tail,
                through_m14=first_year + tail, through_m14_after_time=first_year + tail-time_cost,
                no_draw_balance_m12=START+first_year, first_failed_draw=first_miss,
                months_at_target=sum(x >= TARGET for x in receipts[:MONTHS]),
                hours_total=sum(hours), m3_hourly_cents=(receipts[2] + hours[2]//2)//hours[2])


def check():
    sample = _fixture(LIFT)
    assert measure(*sample) == LIFT and measure(*_fixture(0)) == 0
    assert measure(*_fixture(-100_000)) == -100_000 and _payment(-100_000) == 0
    # A larger test level alone cannot earn a fee if both changes are equal.
    unequal_levels = [_aggregate(x) for x in (18_000_000, 18_800_000, 16_000_000, 16_800_000)]
    assert measure(*unequal_levels) == 0
    for bad in ({"exposures": 999}, {"refunds": None}, {"variable_costs": False}):
        try:
            measure(sample[0] | bad, *sample[1:])
        except ValueError:
            continue
        raise AssertionError("Invalid control accepted")
    cases = dict(base=_scenario(), one_nonpay=_scenario(nonpay=True),
                 zero_lift=_scenario(lift=0), adverse_drift=_scenario(drift=200_000),
                 zero_m7=_scenario(zero_month=7))
    expected = {"base": (436600, 4366000, 873200), "one_nonpay": (327450, 3274500, 654900),
                "zero_lift": (0, 0, 0), "adverse_drift": (327400, 3274000, 654800),
                "zero_m7": (436600, 3929400, 873200)}
    for k, (m3, year, tail) in expected.items():
        s = cases[k]
        assert (s["m3"], s["first_year"], s["tail"]) == (m3, year, tail)
        assert s["monthly_cents"] == [0, 0] + [0 if k == "zero_m7" and i == 7 else m3
                                               for i in range(1, 13)]
        assert s["through_m14_after_time"] == year + tail - 2_130_000
        assert s["shortfall_48000"] > 0 and s["first_failed_draw"] == 1
    assert cases["base"]["m3_after_time"] == 266600 and cases["base"]["first_year_after_time"] == 2236000
    hurdles = dict(month=_minimum(TARGET, 4), one_nonpay=_minimum(TARGET, 3),
                   month_after_time=_minimum(TARGET + 68*WAGE, 4),
                   first_year=_minimum(12*TARGET, 4, 10),
                   first_year_after_time=_minimum(12*TARGET + 852*WAGE, 4, 10))
    assert [h["whole_cents"] for h in hurdles.values()] == [733000, 977200, 1044400, 879500, 1269600]
    assert _payment(LIFT) == 109150
    return dict(basis="assumptions", unit="USD cents", observed_orders=0, upfront=0,
                initial_cash=START, example_per_partner=sample, lift_each=LIFT,
                net_sales_each_25pct=4*LIFT, payment_each=_payment(LIFT), scenarios=cases,
                thresholds=hurdles, time_cost_hourly=WAGE, time_limit_hours=CAP)


if __name__ == "__main__":
    import json
    print(json.dumps(check(), sort_keys=True))
