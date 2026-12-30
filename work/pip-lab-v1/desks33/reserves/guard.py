"""Supplementary, offline budget arithmetic. Never calls any service."""
from fractions import Fraction


def shortfall(row, haircut, floor=3_200_000):
    """No payment for accrued interest. Settlement haircut rounded up to cents."""
    if type(haircut) is not Fraction or not 0 <= haircut <= 1:
        raise ValueError("exact loss fraction required")
    projected_loss = -(-row["outstanding"] * haircut.numerator // haircut.denominator)
    return max(0, floor - (row["cash"] + row["outstanding"] - projected_loss))


def buffer_test(cases):
    original = 4_000_000
    target = 3_200_000
    buffer = 150_000
    scenarios = {k:v for k,v in cases.items() if k.startswith("40000-80-base-")}
    assert len(scenarios)==3
    ret = dict(units="USD cents",core_target=target,opening_cash_buffer=buffer,
               growth_after_buffer=original-target-buffer,tests={})
    for bp in (500,1000):
        haircut = Fraction(bp,10_000)
        needs = {k:[shortfall(r,haircut,target) for r in v["rows"]] for k,v in scenarios.items()}
        worst = max(max(f) for f in needs.values())
        ret["tests"][str(bp)] = dict(required=worst,spare=buffer-worst,
                                    damage_over_buffer=max(0,worst-buffer),
                                    first_month_by_case={k:v.index(max(v)) for k,v in needs.items()})
    return ret


def earned_only():
    """Additional principal can come only from realized surplus after all fees."""
    initial = 2_800_000
    lot = 10_000
    fee = 200
    principal = 930_000
    residual = initial-3*principal
    cash = residual-3*fee
    buckets = {i: (principal,principal*3*i//1000) for i in (1,2,3)}
    production = []
    for month in range(1,13):
        matured, earnings = buckets.pop(month)
        cash += matured+earnings
        new = 0
        if month<=9:
            new = (cash-residual-fee)//lot*lot
            assert new>=matured and new%lot==0
            cash -= new+fee
            buckets[month+3] = new,new*9//1000
            assert residual<=cash<residual+lot
        production.append(dict(month=month,settled_interest=earnings,placed=new,cash=cash))
    return dict(units="USD cents",first_additional_lot=next(
        row["month"] for row in production if row["placed"]>principal),
        added_over_opening=sum(max(0,r["placed"]-principal) for r in production),
        extra_interest_over_control=cash-initial-89_670,
        cash_gain=cash-initial,rows=production)


def qualify(terms):
    """Only a research completeness guard. No execution path exists."""
    required = ("residency","issuer","settled_cash","liquidity","maturity_calendar",
                "minimum_unit","applicable_rate","fees","currency","loss_limit","renewal_terms",
                "payout_cutoff")
    if type(terms) is not dict:
        return list(required)
    return [k for k in required if terms.get(k) is not True]


def check(cases):
    b = buffer_test(cases)
    shadow = earned_only()
    assert b["growth_after_buffer"] == 650_000
    assert b["tests"]["500"]["spare"]>=0 and b["tests"]["1000"]["spare"]<0
    assert shadow["first_additional_lot"]>1
    assert 89_670 < shadow["cash_gain"] < 90_930
    assert shadow["extra_interest_over_control"] == shadow["added_over_opening"]*9//1000
    missing = qualify({})
    for field in missing:
        fixture = {k:True for k in missing}
        assert not qualify(fixture)
        assert qualify(fixture|{field:1}) == [field]
        assert qualify(fixture|{field:None}) == [field]
    return {"buffer":b,"earned_only":shadow,"missing_product_checks":missing,
            "decision":"research_only_no_verified_product"}
