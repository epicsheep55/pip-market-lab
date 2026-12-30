"""Hypothetical service cash ledger. All money is in integer USD cents."""
from collections import Counter


INITIAL = 800
TARGET = 400_000
MONTHLY_HOURS = 112
TIME_COST = 2500


def compare_catalog(old, new):
    """Illustrative local deliverable. Compare exact SKUs only in one currency.

    Tuples contain a nonpersonal SKU, units per pack and price in USD cents.
    Changed packs need human review before comparing prices.
    """
    def catalog(items):
        result = {}
        for sku, pack, price in items:
            if not (type(sku) is str and sku and sku == sku.strip()
                    and sku.isprintable() and type(pack) is int and pack > 0
                    and type(price) is int and price > 0):
                raise ValueError("Incomplete catalog line")
            result.setdefault(sku, []).append((pack, price))
        return result

    a, b = catalog(old), catalog(new)
    changes = []
    for sku in sorted(a.keys() | b.keys()):
        left, right = a.get(sku, []), b.get(sku, [])
        if len(left) > 1 or len(right) > 1:
            changes.append((sku, "duplicate", None))
        elif not left:
            changes.append((sku, "new", None))
        elif not right:
            changes.append((sku, "absent", None))
        elif left[0][0] != right[0][0]:
            changes.append((sku, "pack_review", None))
        elif left != right:
            changes.append((sku, "price_change", right[0][1]-left[0][1]))
    return changes


def model(*, price_usd=600, starts=2, capacity=8, churn=0, lag=1,
          reversal="once", pay_at_delivery=False, hours_per_client=8):
    """Bill service in months 1..12 and track collections and refunds through 15.

    No withdrawals enter this ledger. The separate prefix test checks whether
    the same cash path could cover each withdrawal without a loan.
    """
    if not (all(type(v) is int and v >= 0 for v in
                (price_usd, starts, capacity, churn, lag, hours_per_client))
            and price_usd > 0 and starts <= 20 and lag in (1,2)
            and reversal in ("none","once","each") and type(pay_at_delivery) is bool):
        raise ValueError("Invalid hypothetical terms")
    invoice = 100*price_usd
    fee = 9*price_usd + 50
    setup = 400
    cash = INITIAL - setup
    active = 0
    low = cash
    freeze = None
    settlements, refunds = Counter(), Counter()
    history = []
    for month in range(1, 16):
        hours = 32 if month == 1 else 0
        overhead = service = additions = qualified = 0
        if month <= 12 and not freeze:
            kept = max(0, active - (churn if month > 1 else 0))
            starters = min(starts, capacity-kept)
            clients = kept+starters
            required = hours + 18 + hours_per_client*clients + 2*starters
            operating = (200 if clients else 0) + (1000*clients if pay_at_delivery else 0)
            if required > MONTHLY_HOURS:
                freeze = {"month":month, "reason":"time", "gap_hours":required-MONTHLY_HOURS}
            elif operating > cash:
                freeze = {"month":month, "reason":"cash", "gap_cents":operating-cash}
            else:
                service = active = clients
                qualified, additions, hours = 20, starters, required
                overhead = operating
                cash -= overhead
                low = min(low, cash)
                settlements[month+lag] += service
                if service and (reversal == "each" or (reversal == "once" and month == 7)):
                    refunds[month+lag+1] += invoice
        # Refunds become payable before this month's new receipts clear.
        cash -= refunds[month]
        if cash < 0:
            raise ValueError("Unfunded refund liability")
        low = min(low, cash)
        paid = settlements[month]
        gross = paid*invoice
        platform_conversion = paid*fee
        support = 0 if pay_at_delivery else paid*1000
        cash += gross-platform_conversion-support
        expenses = overhead + (setup if month==1 else 0) + platform_conversion + support
        net = gross-expenses-refunds[month]
        history.append(dict(month=month, active=service, new=additions, qualified=qualified,
                            paid=paid, hours=hours, receipts_cents=gross, expenses_cents=expenses,
                            reversal_cents=refunds[month], net_cents=net,
                            after_time_cents=net-hours*TIME_COST, end_cash_cents=cash))
    year = history[:12]
    prefix = min(r["end_cash_cents"]-INITIAL-r["month"]*TARGET for r in year)
    earned = sum(r["net_cents"] for r in year)
    assert earned == year[-1]["end_cash_cents"]-INITIAL
    assert sum(r["net_cents"] for r in history) == cash-INITIAL
    assert all(0 <= r["hours"] <= MONTHLY_HOURS for r in history)
    return dict(ledger=history, hold=freeze, low_cash_cents=low, prefix_margin_cents=prefix,
                months_at_target=[r["month"] for r in year if r["net_cents"] >= TARGET],
                first_year_net_cents=earned, first_year_target_met=earned>=12*TARGET,
                first_year_hours=sum(r["hours"] for r in year),
                first_year_after_time_cents=sum(r["after_time_cents"] for r in year),
                withdrawals_met=prefix>=0, later_net_cents=cash-INITIAL-earned,
                paid_first_year=sum(r["paid"] for r in year),
                clients_started=sum(r["new"] for r in year))


SCENARIOS = {
    "base": {}, "no_refund": {"reversal":"none"}, "zero_demand":{"starts":0},
    "one_new":{"starts":1}, "four_max":{"capacity":4}, "one_lost":{"churn":1},
    "monthly_refund":{"reversal":"each"}, "extra_delay":{"lag":2},
    "delivery_cost":{"pay_at_delivery":True}, "scope_overrun":{"hours_per_client":12},
}


def hurdles():
    def minimum(test):
        # Each price is a whole dollar. Integer fees avoid cent-rounding artifacts.
        lo, hi = 0, 2000
        while hi-lo > 1:
            mid = (lo+hi)//2
            if test(model(price_usd=mid)):
                hi = mid
            else:
                lo = mid
        assert test(model(price_usd=hi)) and not test(model(price_usd=hi-1))
        return hi
    return dict(normal_month_usd=minimum(lambda x: x["ledger"][5]["net_cents"]>=TARGET),
                refund_month_usd=minimum(lambda x: x["ledger"][8]["net_cents"]>=TARGET),
                normal_after_time_usd=minimum(lambda x: x["ledger"][5]["after_time_cents"]>=TARGET),
                first_year_average_usd=minimum(lambda x: x["first_year_target_met"]))


def check():
    cases = {case: model(**parameters) for case, parameters in SCENARIOS.items()}
    a = cases["base"]
    assert a["first_year_net_cents"] == 4_007_000
    assert a["paid_first_year"] == 76 and a["first_year_hours"] == 936
    assert a["ledger"][5]["net_cents"] == 428_200 and a["ledger"][8]["net_cents"] == 368_200
    assert a["later_net_cents"] == 428_400 and a["low_cash_cents"] == 0
    assert cases["extra_delay"]["hold"] == dict(month=3, reason="cash", gap_cents=200)
    assert cases["delivery_cost"]["hold"] == dict(month=1, reason="cash", gap_cents=1800)
    assert cases["scope_overrun"]["hold"]["reason"] == "time"
    assert all(not z["withdrawals_met"] and not z["first_year_target_met"] for z in cases.values())
    return dict(cases=cases, minimum_whole_dollar_invoice=hurdles())
