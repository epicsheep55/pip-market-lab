"""PIP-218. Exact arithmetic for the upper bound, ledger replay for the two controls."""
from decimal import Decimal, localcontext
from fractions import Fraction as F
from sources import (check, ratio, START, MONTHS, MICRO, COSTS, rounded_trade, iso, month)

SHARES = {"7.75%":F(31,400),"10%":F(1,10)}
HORIZONS = {"year":(0,12), "next4":(12,16), "full":(0,16)}
GOAL = 4000


def show(x, places=10):
    with localcontext() as ctx:
        ctx.prec = 55
        return format(Decimal(x.numerator)/Decimal(x.denominator),f".{places}f")


def coefficients(events, cost):
    multiplier,fee = COSTS[cost]
    return [(ratio(t[5])*multiplier-1,2*fee) for t in events]


def ledger(events, cost, share, action, rounded=False, omit=None):
    fee = COSTS[cost][1]
    coeff = coefficients(events,cost)
    opening = F(START)
    records = []
    for i, (t,(a,b)) in enumerate(zip(events,coeff,strict=True)):
        if rounded:
            eq = opening*MICRO
            check(eq.denominator==1)
            obs = rounded_trade(eq.numerator,share,fee,t[5])
            principal,debit,credit = (F(x,MICRO) for x in obs[1:4])
        else:
            principal = share*opening
            debit,credit = principal+fee,principal*(1+a)-fee
        potential = credit-debit
        if not rounded:
            check(potential==a*share*opening-b)
        keep = i!=omit and (action=="all" or potential>0)
        check(action in ("all","oracle"))
        if not keep:
            principal = debit = credit = F(0)
        net = credit-debit
        closing = opening + net
        check(closing>0 and (action=="all" or closing>=opening))
        records.append(dict(id=i+1,decision=iso(t[0]),asset=t[1],entry=iso(t[2]),sale=iso(t[3]),
               reason=t[4],ratio_hex=t[5],kept=int(keep),opening=opening,principal=principal,
               debit=debit,credit=credit,net=net,closing=closing,potential=potential))
        opening = closing
    return records


def monthly(rows):
    balance,cash = F(START),F(START)
    result = []
    for m in MONTHS:
        buys = [r for r in rows if r["kept"] and r["entry"][:7]==m]
        sales = [r for r in rows if r["kept"] and r["sale"][:7]==m]
        held = [r for r in rows if r["kept"] and r["entry"][:7]<=m<r["sale"][:7]]
        check(len(held)<=1)
        debit = sum((r["debit"] for r in buys),F(0))
        credit = sum((r["credit"] for r in sales),F(0))
        carry = sum((r["debit"] for r in held),F(0))
        cash += credit-debit
        gain = sum((r["net"] for r in sales),F(0))
        check(cash+carry==balance+gain and cash>=0,"cash reconciliation")
        result.append(dict(month=m,opening=balance,buys=len(buys),sales=len(sales),net=gain,
               closing=balance+gain,debits=debit,credits=credit,open_debit=carry,cash=cash,
               gained_4000=int(gain>=GOAL)))
        balance += gain
    check(all(result[j]["open_debit"]==0 for j in (5,11,15)) and balance==rows[-1]["closing"])
    return result


def summary(months, rows, part):
    left,right = HORIZONS[part]
    group = months[left:right]
    best = max(group,key=lambda r:r["net"])
    worst = min(group,key=lambda r:r["net"])
    start,end = group[0]["opening"],group[-1]["closing"]
    n = sum(m["sales"] for m in group)
    months_hit = [m["month"] for m in group if m["net"]>=GOAL]
    want = (right-left)*GOAL
    ticks = [r for r in rows if group[0]["month"]<=r["sale"][:7]<=group[-1]["month"]]
    check(sum(r["kept"] for r in ticks)==n)
    check(sum(r["net"] for r in ticks)==end-start)
    return dict(window=part,start=show(start),end=show(end),net=show(end-start),
                average_month=show((end-start)/(right-left)),goal_net=want,goal_end=show(start+want),
                shortfall=show(start+want-end),met_average=int(end-start>=want),
                best=best["month"],best_net=show(best["net"]),worst=worst["month"],worst_net=show(worst["net"]),
                hits=len(months_hit),months=" ".join(months_hit),all_months=int(len(months_hit)==right-left),
                available=len(ticks),sales=n,skips=len(ticks)-n,at_least_100=int(n>=100),
                winning_sales=sum(r["net"]>0 for r in ticks),
                losing_sales=sum(r["net"]<0 for r in ticks),
                up_months=sum(m["net"]>0 for m in group),down_months=sum(m["net"]<0 for m in group))


def best_at_count(coeff,share,at_least=100,start=START):
    # Store all feasible balances at a common denominator, increasing it once per step.
    # Counts saturate at the minimum. Each tuple includes a chronological subset certificate.
    if len(coeff)<at_least:
        return None
    denom = 10_000
    states = {0:(start*denom,0)}
    for index,(a,b) in enumerate(coeff):
        step = 1+share*a
        p,q = step.numerator,step.denominator
        check(p>0 and denom%b.denominator==0)
        subtract = b.numerator*(denom//b.denominator)*q
        after = {k:(value*q,taken) for k,(value,taken) in states.items()}
        for k,(value,taken) in states.items():
            newk = min(k+1,at_least)
            candidate = value*p-subtract
            if newk not in after or candidate>after[newk][0]:
                after[newk] = (candidate,taken|(1<<index))
        states = after
        denom *= q
    best,mask = states[at_least]
    kept = [j for j in range(len(coeff)) if mask>>j&1]
    check(len(kept)>=at_least)
    replay = F(start)
    for i in kept:
        a,b = coeff[i]
        replay += replay*share*a-b
    check(replay==F(best,denom) and replay>0,"DP witness")
    return replay,kept


def maximum(coeff,share):
    # Exact integer recurrence, in USD. Ignore nonpositive opportunities.
    v,d = START*10000,10000
    for a,b in coeff:
        if a<=0:
            continue
        f = a*share
        delta = v*f.numerator - b.numerator*(d//b.denominator)*f.denominator
        if delta>0:
            v,d = v*f.denominator+delta,d*f.denominator
    return F(v,d)


def minimum_share(coeff,goal=88000):
    lo,hi = F(0),F(1)
    if maximum(coeff,hi)<goal:
        return None
    for _ in range(48):
        mid = (lo+hi)/2
        if maximum(coeff,mid)<goal:
            lo = mid
        else:
            hi = mid
    low,high = maximum(coeff,lo),maximum(coeff,hi)
    check(low<goal<=high)
    return dict(lower_percent=show(lo*100,14),upper_percent=show(hi*100,14),
                lower_fraction=str(lo),upper_fraction=str(hi),lower_end=show(low,14),upper_end=show(high,14))


def export(row):
    return {k: show(v) if type(v)==F else v for k,v in row.items()}


def make_case(family, events, control, price, share_name):
    share = SHARES[share_name]
    identity = dict(calendar=family,cost=price,share=share_name)
    paths,months,totals,counts = [],[],[],[]
    n_year = sum(month(t[3])<"2026-08" for t in events)
    coeff = coefficients(events,price)
    for mode in ("continuous","budget"):
        for policy in ("all","oracle"):
            tag = identity | dict(mode=mode,policy=policy)
            rows = ledger(events,price,share,policy,mode=="budget")
            by_month = monthly(rows)
            paths.extend(tag|export(row) for row in rows)
            months.extend(tag|export(row) for row in by_month)
            totals.extend(tag|summary(by_month,rows,window) for window in HORIZONS)
            if mode=="continuous" and policy=="oracle":
                ideal = rows
                for part,n in (("year",n_year),("full",len(events))):
                    optimum = maximum(coeff[:n],share)
                    check(optimum==rows[n-1]["closing"])
                    constrained = best_at_count(coeff[:n],share)
                    entry = identity|dict(window=part,available=n,minimum=100,feasible=constrained is not None)
                    if constrained is not None:
                        value,witness = constrained
                        check(value<=optimum and (value==optimum or sum(r["kept"] for r in rows[:n])<100))
                        entry.update(end=show(value),net=show(value-START),sales=len(witness),
                                     met_average=value>=START+GOAL*HORIZONS[part][1],
                                     kept_1based=[i+1 for i in witness])
                    counts.append(entry)
            if mode=="budget" and policy=="oracle":
                check(rows[n_year-1]["closing"]<=ideal[n_year-1]["closing"])
                check(rows[-1]["closing"]<=ideal[-1]["closing"])
    best = max(range(n_year),key=lambda j: ideal[j]["net"])
    omitted = ledger(events[:n_year],price,share,"oracle",omit=best)
    y_without = omitted[-1]["closing"]
    check(y_without<=ideal[n_year-1]["closing"])
    change = identity|dict(removed_order=best+1,asset=ideal[best]["asset"],
        sale=ideal[best]["sale"],removed_net=show(ideal[best]["net"]),year_end_without=show(y_without),
        remaining_sales=sum(r["kept"] for r in omitted),met_average=y_without>=88000)
    m,f = COSTS[price]
    control_rows = []
    for checkpoint,h in control.items():
        net = share*START*(ratio(h)*m-1)-2*f
        control_rows.append(identity|dict(window=checkpoint,amount=show(share*START),idle=START,
                                  sol_net=show(net),sol_end=show(START+net)))
    return paths,months,totals,counts,change,control_rows

