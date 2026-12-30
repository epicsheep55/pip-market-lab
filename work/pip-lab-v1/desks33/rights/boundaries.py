"""Supplemental algebra on the registered assumptions. No new asset or payment scenario."""
from copy import deepcopy


def require(x):
    if not x:
        raise AssertionError("boundary")


def first_at_least(net, threshold):
    left,right=0,1
    while net(right)<threshold:
        right*=2
        require(right<=2**44)
    while left+1<right:
        middle=(left+right)//2
        if net(middle)>=threshold:
            right=middle
        else:
            left=middle
    require(net(right-1)<threshold<=net(right))
    return {"gross":right,"one_cent_below_net":net(right-1),"at_boundary_net":net(right)}


def check(model,d):
    unit=d["assumed_all_in_cost"]
    annual=d["annual_surplus_test"]
    cap=135000
    estimate=d["portfolios"]
    portfolios=d["scaled_months"]
    first=estimate["first"]["scaled"]
    lots=first["lots"]
    # Ceiling is optimistic. Splitting a collection can increase cent rounding.
    keep=lambda x:(98*x)//100
    ceiling=lots*(keep(cap)-unit)
    require(ceiling==first["by12"]["surplus"]==1220700 and ceiling<annual)
    by_cap=first_at_least(lambda x:lots*(keep(x)-unit),annual)
    available_without_cap=sum(q["claim"] for q in d["scenarios"]["first"])
    require(available_without_cap<by_cap["gross"])
    # After the first two payments and a default, how much gross recovery is needed?
    deficit=estimate["default_zero"]["single"]["by12"]["unrecovered"]
    target=first_at_least(keep,deficit)
    claim=d["scenarios"]["default_25"][2]["allocated"]
    require(target["gross"]<=claim and claim==36_000)
    # Royalty Q4 has no advance left. Only Q4 gross receipts vary in this inversion.
    royalty=d["scenarios"]["royalty"]
    require(royalty[-1]["unrecouped"]==0 and royalty[-1]["recoupment"]==0)
    earlier=sum(r["net"] for r in royalty[:-1])
    royalty_net=lambda x:keep((x*9//10)*8//10)
    last=first_at_least(royalty_net,unit-earlier)
    last["additional_receipts_vs_q4"]=last["gross"]-royalty[-1]["gross"]
    require(last["additional_receipts_vs_q4"]>0)
    require(royalty_net(royalty[-1]["gross"])==royalty[-1]["net"])
    # Liquidity at the first withdrawal is bounded by uncommitted cash for any lot count.
    counts=[]
    for n in range(lots+1):
        trial=model["monthly"](d["scenarios"]["first"],4_000_000,n)
        require(trial[0]["opening"]<=4_000_000 and trial[0]["withdrawal"]==0)
        counts.append(sum(x["withdrawal"]>0 for x in trial))
    require(max(counts)==3)
    for name,v in estimate.items():
        require(v["tiny"]["lots"]==0 and v["tiny"]["by16"]["cash"]==800)
        require(v["scaled"]["renewed"]==0)
        require(all(row["received"]==0 or row["gross"]>0 for row in portfolios[name]))
    controls=0
    for key,bad in (("receipt_month",3),("receipt_month",True),("allocated",1),("written_off",1),
                    ("collected",0),("fee",-1),("fee",0),("net",False),("quarter",False)):
        faulty=deepcopy(d["scenarios"]["first"])
        faulty[0][key]=bad
        try:
            model["monthly"](faulty,4_000_000,39)
        except ValueError:
            controls+=1
    require(controls==9)
    return dict(unit="USD cents",scope="Additional break-even diagnostics under the registered fictional terms.",
                maximum_modeled_cap_surplus=ceiling,annual_surplus_required=annual,
                annual_surplus_shortfall=annual-ceiling,minimum_gross_per_lot_for_target=by_cap,
                pre_cap_full_term_claim=available_without_cap,recovery_needed_after_default=target,
                recovery_compared_with_claim=claim,royalty_q4_for_break_even=last,
                integer_lot_counts_checked=len(counts),max_funded_months=max(counts),
                rejected_cash_changes=controls)
