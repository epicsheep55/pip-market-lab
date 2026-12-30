"""PIP-197. Account arithmetic isolated from decisions or market access."""
from decimal import Decimal, localcontext
from tape import CASES, RATES, Q, check, month, pre_fixed


def proportions(net,start):
    check(start>0 and start+net>0,"positive return denominator")
    with localcontext() as ctx:
        ctx.prec=40
        ret=Decimal(net)/Decimal(start)
        pace=ctx.power(1+ret,Decimal(1)/6)-1
        return dict(six_month_pct=format(ret*100,".12f"),constant_monthly_pct=format(pace*100,".12f"),
                    reaches_compound_target=(start+net)*100**6>=start*101**6)


def no_room(start,principal,ceiling,f,events,values):
    check(all(type(v) is int for v in (start,principal,ceiling,f)) and min(start,principal,ceiling)>0 and f>=0,
          "funding units")
    cash=start
    for index,(e,v) in enumerate(zip(events,values,strict=True)):
        cap=min(cash//10,ceiling)
        if principal+2*f>cap:
            return dict(index=index,decision=e["decision"],cash=cash,required=principal+2*f,available=cap)
        cash+=v
        check(cash>=0,"cash sequence")
    return None


def drawdown(start,values):
    peak=cash=start
    largest=0
    for v in values:
        cash+=v
        peak=max(peak,cash)
        largest=max(largest,peak-cash)
    return largest


def removal(values,months,mode):
    if mode=="all":
        return None,0,()
    if mode=="sale":
        j=max(range(len(values)),key=values.__getitem__)
        return (j,values[j],(j,)) if values[j]>0 else (None,0,())
    check(mode in ("month","literal"),"deletion rule")
    totals={}
    for d,v in zip(months,values,strict=True):
        totals[d]=totals.get(d,0)+v
    top=max(sorted(totals),key=totals.__getitem__)
    if mode=="month" and totals[top]<=0:
        return None,0,()
    return top,totals[top],tuple(i for i,s in enumerate(months) if s==top)


def pricing(principal,ratios,q,f):
    return [pre_fixed(principal,q,r)-2*f for r in ratios]


def variant(values,months,mode,spec,f,events,sol):
    start,p,ceiling=spec
    label,gain,omit=removal(values,months,mode)
    keep=[j for j in range(len(events)) if j not in omit]
    stream=[values[j] for j in keep]
    blocked=no_room(start,p,ceiling,f,[events[j] for j in keep],stream)
    net=sum(stream)
    check(net==sum(values)-gain,"deletion")
    return dict(removed=events[label]["decision"] if mode=="sale" and label is not None else label,
                gain=gain,n=len(keep),net=net,first_failure=blocked,
                budget_end=None if blocked else start+net,above_cash=net>0,above_sol=net>sol,
                count_100=len(keep)>=100,passes_budget_comparison=blocked is None and net>max(0,sol))


def monthly(ids,spec,events,net,f,months):
    start,p,ceiling=spec
    keys=[]
    diagnostics=[]
    settled=cash=start
    for m in months:
        purchases=[i for i,r in enumerate(events) if month(r["entry"])==m]
        sales=[i for i,r in enumerate(events) if month(r["sale"])==m]
        change=sum(net[i] for i in sales)
        taken=(p+f)*len(purchases)
        recovered=sum(p+f+net[i] for i in sales)
        pending=[r for r in events if month(r["entry"])<=m<month(r["sale"])]
        open_cost=(p+f)*len(pending)
        cash+=recovered-taken
        check(len(pending)<=1 and cash+open_cost==settled+change,"calendar cash "+m)
        keys.append(dict(**ids,month=m,opening=settled,n=len(sales),net=change,end=settled+change,
                         debits=taken,credits=recovered,cash_end=cash,open_cost=open_cost))
        diagnostics.append(dict(**ids,month=m,above_one=100*change>settled,equals_one=100*change==settled,
                      above_fixed=100*change>start,equals_fixed=100*change==start,at_least_ten_thousand=change>=10000*Q,
                      purchases=len(purchases),wins=sum(net[i]>0 for i in sales),stops=sum(events[i]["reason"]=="stop" for i in sales),
                      cross_in=sum(month(events[i]["entry"])!=m for i in sales),open_symbol=pending[0]["symbol"] if pending else None,
                      percent=format(Decimal(100)*change/settled,".12f")))
        settled+=change
    check(cash==settled==start+sum(net) and sum(r["n"] for r in keys)==len(events),"final cash")
    return keys,diagnostics


def tolerance(ids,mode,spec,q,f,events,ratios,months,sol_ratio):
    start,p,ceiling=spec
    def evaluate(total):
        cash=pricing(p,ratios,total,f)
        label,selected,skip=removal(cash,months,mode)
        return sum(cash)-selected
    if evaluate(q)<=0:
        cap=None
        failed=q
    else:
        lo,hi=q,Q
        check(evaluate(hi)<=0,"upper slippage endpoint")
        while hi-lo>1:
            mid=(lo+hi)//2
            if evaluate(mid)>0:
                lo=mid
            else:
                hi=mid
        cap,failed=lo,hi
    witness=dict(**ids,mode=mode,original_q=q,cap_q=cap,extra_q=cap-q if cap is not None else None,
                 at_cap=evaluate(cap) if cap is not None else None,fail_q=failed,at_failure=evaluate(failed))
    check((cap is None and failed==q or cap is not None and failed==cap+1 and witness["at_cap"]>0)
          and witness["at_failure"]<=0,"one-tick threshold")
    assessments={}
    for field,amount in (("initial",q),("pass",cap),("fail",failed)):
        if amount is None:
            assessments[field]=None
            continue
        sol=pre_fixed(p,amount,sol_ratio)-2*f
        alt=variant(pricing(p,ratios,amount,f),months,mode,spec,f,events,sol)
        check(alt["net"]==evaluate(amount),"threshold replay")
        assessments[field]=dict(total_q=amount,sol=sol,**alt)
    return witness,dict(**ids,mode=mode,**assessments)


def account(w,c,r,events,ref):
    ids=dict(window=w,case=c,rate=r)
    spec=CASES[c]
    start,p,ceiling=spec
    q,f=RATES[r]
    ratios=[float.fromhex(e["ratio_hex"]) for e in events]
    months=[month(e["sale"]) for e in events]
    control=float.fromhex(ref["ratio_hex"])
    values=pricing(p,ratios,q,f)
    gross=sum(pricing(p,ratios,0,0))
    sol=pre_fixed(p,q,control)-2*f
    check(p+2*f<=min(start//10,ceiling),"illustrative passive budget")
    cuts={mode:variant(values,months,mode,spec,f,events,sol) for mode in ("all","sale","month","literal")}
    statement,flags=monthly(ids,spec,events,values,f,ref["months"])
    full=cuts["all"]
    sales=cuts["sale"]
    monthly_best=cuts["month"]
    total_debit=sum(x["debits"] for x in statement)
    total_credit=sum(x["credits"] for x in statement)
    net=sum(values)
    check(total_credit-total_debit==net==full["net"],"proceeds")
    fix=2*f*len(events)
    stop=full["first_failure"]
    def count(k):
        return sum(r[k] for r in flags)
    path=dict(**ids,start=start,principal=p,ceiling=ceiling,n=len(events),gross=gross,proportional_only=net+fix,
          fixed_only=gross-fix,net=net,debits=total_debit,credits=total_credit,wins=sum(v>0 for v in values),
          stops=sum(e["reason"]=="stop" for e in events),draw=drawdown(start,values),sol=sol,
          budget_end=full["budget_end"],first_block=stop["decision"] if stop else None,best_sale=sales["gain"],
          no_sale_net=sales["net"],no_sale_n=sales["n"],best_month=monthly_best["gain"],
          no_month_net=monthly_best["net"],no_month_n=monthly_best["n"],above_one=count("above_one"),
          above_fixed=count("above_fixed"),positive_months=sum(m["net"]>0 for m in statement),
          negative_months=sum(m["net"]<0 for m in statement),at_least_ten_thousand=count("at_least_ten_thousand"))
    restrictions=(p<=620000 and p+2*f<=820000)
    check(restrictions==(c!="scaled"),"historical ceiling")
    extras=dict(**ids,arithmetic_end=start+net,settled_gain_percent=proportions(net,start),cuts=cuts,
              original_caps_compatible=restrictions,original_cap_budget_end=full["budget_end"] if restrictions else None,
              sol_end=start+sol,sol_exceeds_original_principal=not restrictions,fixed_cost=fix,
              proportional_cost=gross-net-fix,equals_one=count("equals_one"),equals_fixed=count("equals_fixed"),
              flat_months=sum(m["net"]==0 for m in statement),
              all_reach_one=not stop and count("above_one")+count("equals_one")==6,
              all_reach_fixed=not stop and count("above_fixed")+count("equals_fixed")==6,
              highest_month_value=max(m["net"] for m in statement),lowest_month_value=min(m["net"] for m in statement))
    priced=[]
    cash=start
    for i,(e,v) in enumerate(zip(events,values,strict=True)):
        before=cash
        cash+=v
        priced.append(dict(**ids,decision=e["decision"],entry=e["entry"],symbol=e["symbol"],sale=e["sale"],
                           reason=e["reason"],ratio_hex=e["ratio_hex"],principal=p,q=q,f=f,
                           gross=pre_fixed(p,0,ratios[i]),debit=p+f,credit=p+f+v,net=v,arithmetic_end=cash,
                           cash_before=before,budget_end=cash if not stop or i<stop["index"] else None))
    tests=[tolerance(ids,mode,spec,q,f,events,ratios,months,control) for mode in ("all","sale","month")]
    return path,extras,statement,flags,priced,[v[0] for v in tests],[v[1] for v in tests]
