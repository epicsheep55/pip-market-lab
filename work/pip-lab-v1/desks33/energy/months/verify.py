"""Synthetic operator-funded roof lease. No data acquisition or file writes."""
import json

# Integer USD cents and ILS agorot throughout. Rates are agorot per USD.
OPEN, SMALL, LARGE = 100_000, 800, 4_000_000
SETUP, RENT, ADMIN, REPAIR = 180_000, 66_000, 2_000, 360_000
RATES = {"3.24": 324, "3.60": 360, "3.96": 396}
GOAL = 400_000


def ceildiv(n, d):
    return -(-n // d)


def deliver(usd):
    return usd * 3582 // 1000


def fund(ils):
    # Minimum whole USD cents sufficient after the 0.5% charge.
    usd = ceildiv(ils * 1000, 3582)
    assert deliver(usd) >= ils and (usd == 0 or deliver(usd - 1) < ils)
    return usd


def reconvert(ils, rate):
    return ils * 995 // (10 * rate)


def needed(usd, rate):
    return ceildiv(usd * 10 * rate, 995)


def schedule(initial_usd=LARGE, rent=RENT, default=None):
    """Return full path. A default cuts off receipts starting on its named month."""
    assert type(initial_usd) is int and initial_usd >= 0
    assert type(rent) is int and rent >= 0
    assert default is None or (type(default) is int and 1 <= default <= 120)
    if initial_usd < OPEN:
        return dict(status="below opening budget", idle_usd=initial_usd,
                    opening_gap_usd=OPEN-initial_usd, setup_only_usd=fund(SETUP),
                    setup_gap_usd=max(0, fund(SETUP)-initial_usd),
                    converted_ils=0, topups_usd=0, credit_ils=0,
                    net_usd=None, full_months=0, actual_gap_usd=12*GOAL, ledger=[])
    usd = initial_usd - OPEN
    opening = deliver(OPEN)
    local = opening - SETUP
    topups = delivered = scheduled = earned = paid = lost = pending = 0
    unpaid_earned = outstanding = 0
    first_need = first_gap = None
    minimum = local
    recovery, reversal, ledger = [], [], []
    net = -SETUP
    for month in range(1, 121):
        # The prior month's amount comes due before today's obligations.
        due = pending
        pending = rent if month % 3 == 0 else 0
        scheduled += pending
        # No contractual rights assumed for quarters after default. Preserve
        # the notional full schedule to measure foregone receipts separately.
        accrual = pending if default is None or month < default else 0
        earned += accrual
        receipt = due if default is None or month < default else 0
        unpaid_earned += outstanding - receipt
        outstanding = accrual
        lost += due - receipt
        paid += receipt
        expense = ADMIN + (REPAIR if month == 61 else 0)
        prev, net = net, net + receipt - expense
        if prev < 0 <= net:
            recovery.append(month)
        if net < 0 <= prev:
            reversal.append(month)
        before_support = opening + net
        minimum = min(minimum, before_support)
        local += receipt - expense
        extra = 0
        if local < 0:
            if first_need is None:
                first_need, first_gap = month, -local
            extra = fund(-local)
            if extra > usd:
                return dict(status="insufficient idle USD", failure_month=month,
                            required_usd=extra, idle_usd=usd, ledger=ledger)
            usd -= extra
            topups += extra
            delivered += deliver(extra)
            local += deliver(extra)
        assert local >= 0 and local == before_support + delivered
        assert initial_usd == usd + OPEN + topups
        assert scheduled == paid + lost + pending
        assert earned == paid + unpaid_earned + outstanding
        ledger.append(dict(month=month, scheduled_ils=pending, earned_ils=accrual, due_ils=due, received_ils=receipt,
                           missed_ils=due-receipt, expense_ils=expense, net_ils=net,
                           local_ils=local, unsupported_ils=before_support, topup_usd=extra))
    exits = {}
    for label, rate in RATES.items():
        returned = reconvert(local, rate)
        out = usd + returned
        sale = max(0, needed(initial_usd-usd, rate)-local)
        assert usd + reconvert(local+sale, rate) >= initial_usd
        if sale:
            assert usd + reconvert(local+sale-1, rate) < initial_usd
        exits[label] = dict(returned_usd=returned, total_usd=out, gain_usd=out-initial_usd,
                            exit_cost_usd=local*100//rate-returned, required_sale_ils=sale)
    # Diagnostic conversion only. The plan permits actual reconversion at month 120.
    year = [r['received_ils'] - r['expense_ils'] for r in ledger[:12]]
    usable = [reconvert(max(0, v), 360) for v in year]
    year_one = dict(operating_ils=sum(year), after_setup_ils=sum(year)-SETUP,
                    peak_month_ils=max(year),
                    no_receipt_months=sum(r["received_ils"] == 0 for r in ledger[:12]),
                    peak_month_usd_equiv=max(usable), full_months=sum(v >= GOAL for v in usable),
                    best_gap_usd_equiv=min(max(GOAL-v, 0) for v in usable),
                    worst_gap_usd_equiv=max(max(GOAL-v, 0) for v in usable),
                    actual_usd_paid=0, actual_gap_usd=GOAL*12)
    return dict(status="complete", initial_usd=initial_usd, converted_ils=opening,
                entry_cost_ils=OPEN*360//100-opening, reserve_ils=opening-SETUP, idle_usd=usd,
                admin_ils=120*ADMIN, repair_ils=REPAIR, setup_ils=SETUP,
                scheduled_ils=scheduled, earned_ils=earned, uncollectible_earned_ils=unpaid_earned,
                post_default_scheduled_ils=scheduled-earned, received_ils=paid, missed_ils=lost,
                pending_ils=pending, pending_earned_ils=outstanding,
                collected_count=sum(r["received_ils"] > 0 for r in ledger),
                net_ils=net, settled_ils=local, unsupported_end_ils=opening+net,
                max_unsupported_gap_ils=max(0, -minimum), first_need=first_need,
                first_gap_ils=first_gap, topups_usd=topups, topups_ils=delivered,
                recovery=recovery, reversal=reversal, year_one=year_one, exits=exits,
                actual_residual_ils=None, removal_cost_ils=None, ledger=ledger)


def limits():
    costs = SETUP + 120*ADMIN + REPAIR
    assert costs == 780_000
    local = ceildiv(costs, 39)
    assert schedule(rent=local)["net_ils"] == 0 > schedule(rent=local-1)["net_ils"]
    usd = {}
    for label, rate in RATES.items():
        minimum = ceildiv(costs + needed(OPEN, rate) - deliver(OPEN), 39)
        low, high = (schedule(rent=r)["exits"][label] for r in (minimum-1, minimum))
        assert low["gain_usd"] < 0 <= high["gain_usd"]
        assert reconvert(needed(OPEN, rate)-1, rate) == OPEN-1
        assert reconvert(needed(OPEN, rate), rate) == OPEN
        usd[label] = minimum
    # A payment earned at month 36 is due at month 37. Default then loses it.
    early, later = schedule(default=37), schedule(default=38)
    assert early["net_ils"] == -54_000 and later["net_ils"] == 12_000
    assert early["exits"]["3.60"]["gain_usd"] < 0 <= later["exits"]["3.60"]["gain_usd"]
    assert later["exits"]["3.96"]["gain_usd"] < 0
    assert schedule(default=41)["exits"]["3.96"]["gain_usd"] >= 0
    short = schedule(default=22)
    assert short["first_need"] == 108 and short["max_unsupported_gap_ils"] == 25_800
    assert schedule(default=23)["first_need"] is None
    assert schedule(initial_usd=OPEN, default=22)["failure_month"] == 108
    for month in range(1, 121):
        case = schedule(default=month)
        assert (case['topups_usd'] == 0) == (month >= 23)
        assert (case['net_ils'] >= 0) == (month >= 38)
        for label in RATES:
            assert (case['exits'][label]['gain_usd'] >= 0) == (month >= (41 if label == '3.96' else 38))
    return dict(min_rent_ils=local, min_rent_ils_for_usd=usd, min_full_receipts=12,
                max_missed_of_39=27, first_default_preserving_local=38,
                default_37_net_ils=early["net_ils"], default_38_net_ils=later["net_ils"],
                min_receipts_without_topup=7, default_22_first_need=short["first_need"],
                default_22_topup_usd=short["topups_usd"],
                default_22_max_gap_ils=short["max_unsupported_gap_ils"])


def verify():
    out = {"units": "USD cents and ILS agorot", "small": schedule(SMALL), "thresholds": limits()}
    assert out["small"]["setup_gap_usd"] == 49_452
    assert out["small"]["opening_gap_usd"] == 99_200
    assert out["small"]["idle_usd"] == SMALL and not out["small"]["ledger"]
    test = [
        ("regular", {}, 39, 1_794_000, [13], [], (560937, 494844, 440767)),
        ("default", {"default": 61}, 19, 474_000, [13], [], (155567, 130010, 109100)),
        ("half", {"rent": RENT//2}, 39, 507_000, [22, 64], [61], (165701, 139131, 117392)),
    ]
    for name, args, count, net, recover, reverse, gains in test:
        c = schedule(**args)
        rows = c.pop("ledger")
        rent = args.get("rent", RENT)
        assert c["received_ils"] == count*rent and c["pending_ils"] == rent
        assert c["scheduled_ils"] == 40*rent and c["missed_ils"] == (39-count)*rent
        assert c["earned_ils"] == (20 if name == "default" else 40)*rent
        assert c["pending_earned_ils"] == (0 if name == "default" else rent)
        assert c["uncollectible_earned_ils"] == (rent if name == "default" else 0)
        assert c["year_one"]["peak_month_ils"] == rent-ADMIN
        assert c["year_one"]["no_receipt_months"] == 9
        if name == "default":
            assert rows[59]["earned_ils"] == rows[60]["missed_ils"] == RENT
            assert not any(r["earned_ils"] or r["received_ils"] for r in rows[60:])
        assert c["recovery"] == recover and c["reversal"] == reverse
        assert c["net_ils"] == net and c["settled_ils"] == deliver(OPEN)+net
        assert not c["topups_usd"] and c["first_need"] is None
        assert not c["year_one"]["full_months"] and c["year_one"]["operating_ils"] == 3*rent-12*ADMIN
        assert [r['month'] for r in rows if r['received_ils']] == list(range(4, 4 + 3*count, 3))
        assert tuple(e["gain_usd"] for e in c["exits"].values()) == gains
        for m, row in enumerate(rows, 1):
            expected = min(count, (m-1)//3)*rent - SETUP - m*ADMIN - (m>=61)*REPAIR
            assert row["net_ils"] == expected
        if name == "half":
            assert rows[60]["net_ils"] == -2_000 and rows[63]["net_ils"] == 25_000
        out[name] = c
    return out


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True))
