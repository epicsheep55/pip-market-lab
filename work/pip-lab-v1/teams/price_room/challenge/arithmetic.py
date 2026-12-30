"""PIP-190 critic. Search strict monetary and funding limits independently."""
from pathlib import Path
from math import floor
import runpy

HERE=Path(__file__).resolve().parent
lib=runpy.run_path(str(HERE/"sources.py"))
require, P, START, prefee=(lib[k] for k in ("require","P","START","prefee"))
DETAILS=(0,10,20,50)
FIXED=(0,310,3100,6200)


def at_most(*caps):
    return None if None in caps else min(caps)


def largest(predicate,outside):
    require(type(outside) is int and outside>0 and not predicate(outside),"no finite bound")
    if not predicate(0):
        return None
    ok,bad=0,outside
    while bad>ok+1:
        f=(ok+bad)//2
        if predicate(f):
            ok=f
        else:
            bad=f
    return ok


def fits(cash,fee):
    require(type(cash) is int and cash>=0 and type(fee) is int and fee>=0,"invalid money")
    return P+2*fee<=min(820000,cash//10)


def replay(changes,dates,fee):
    """Never credit a future sale before today's purchase. Halt on the first shortfall."""
    require(len(changes)==len(dates)>0 and all(type(x) is int for x in changes) and
            all(type(x) is int for x in dates) and
            all(a<b for a,b in zip(dates,dates[1:])),"invalid historical sequence")
    cash=START
    for j,(x,d) in enumerate(zip(changes,dates,strict=True)):
        if not fits(cash,fee):
            limit=min(820000,cash//10)
            return dict(closed=j,blocked_decision=d,cash_before=cash,required=P+2*fee,available=limit,
                        shortfall=P+2*fee-limit,ending_cash=None)
        cash-=P+fee
        cash+=P+x-fee
        require(cash>=0,"borrowed")
    return dict(closed=len(changes),blocked_decision=None,ending_cash=cash)


def funding(changes,dates):
    search=largest(lambda f: replay(changes,dates,f)["ending_cash"] is not None,100001)
    # Separate proof by intersection of all preceding settled prefixes.
    allowed=100000
    total=START
    for j,x in enumerate(changes):
        allowed=min(allowed,(total-10*P)//(2*j+20))
        total+=x
    require(search==(None if allowed<0 else allowed),"prefix and chronological funding disagree")
    edge=None if search is None else replay(changes,dates,search)
    over=replay(changes,dates,0 if search is None else search+1)
    require(over["ending_cash"] is None and (edge is None or edge["ending_cash"] is not None),
            "funding boundary")
    return dict(cap=search,at=edge,beyond=over)


def strict_limits(changes,dates,sol):
    n=len(changes)
    require(n>1 and type(sol) is int,"missing SOL or too few sales")
    total=sum(changes)
    def margins(f):
        net=total-2*n*f
        return (net,net-(sol-2*f))
    out={}
    for label,fn,num,den in (
            ("cash",lambda f:margins(f)[0],total,2*n),
            ("sol",lambda f:margins(f)[1],total-sol,2*(n-1)),
            ("joint",lambda f:min(margins(f)),None,None)):
        cap=largest(lambda f:fn(f)>0,abs(total)+abs(sol)+1)
        if num is not None:
            require(cap==((num-1)//den if num>0 else None),"strict arithmetic")
        else:
            require(cap==at_most(out["cash"]["cap"],out["sol"]["cap"]),"intersection")
        at=fn(cap) if cap is not None else None
        beyond=fn(0 if cap is None else cap+1)
        require((at is None or at>0) and beyond<=0,"one tick must fail")
        out[label]=dict(cap=cap,at=at,beyond=beyond)
    out["budget"]=funding(changes,dates)
    out["affordable_joint"]=at_most(out["budget"]["cap"],out["joint"]["cap"])
    out["affordable_cash"]=at_most(out["budget"]["cap"],out["cash"]["cap"])
    out["n"]=n
    out["total"]=total
    return out


def trim(changes,dates,fee):
    require(type(fee) is int and fee>=0 and len(changes)==len(dates)>0,"bad deletion")
    best=max(changes)
    if best<=2*fee:
        return changes,dates,None
    j=changes.index(best)
    return changes[:j]+changes[j+1:], dates[:j]+dates[j+1:], dates[j]


def conditional_budget(original,omitted,best):
    """Ranges for removal only while the winner remains net positive."""
    switch=(best+1)//2
    intervals=[]
    if switch and omitted is not None:
        intervals.append([0,min(switch-1,omitted)])
    if original is not None and original>=switch:
        intervals.append([switch,original])
    return dict(no_winner_from=switch,intervals=intervals,
                largest=max((p[1] for p in intervals),default=None),
                gap=bool(len(intervals)==2 and intervals[0][1]+1<intervals[1][0]))


def calendar(changes,dates,sol):
    main=strict_limits(changes,dates,sol)
    retained,after,drop=trim(changes,dates,0)
    reduced=main if drop is None else strict_limits(retained,after,sol)
    best=max(0,max(changes))
    dynamic=conditional_budget(main["budget"]["cap"],reduced["budget"]["cap"],best)
    require(not dynamic["gap"],"removing an unprofitable trade cannot worsen later funding")
    for point in {0,max(0,dynamic["no_winner_from"]-1),dynamic["no_winner_from"],
                  *(f for ab in dynamic["intervals"] for f in (ab[0],ab[1],ab[1]+1))}:
        a,d,_=trim(changes,dates,point)
        eligible=replay(a,d,point)["ending_cash"] is not None
        require(eligible==any(lo<=point<=hi for lo,hi in dynamic["intervals"]),"conditional switch")
    return dict(full=main,omitted=reduced,best=best,first_best_decision=drop,sol=sol,conditional_budget=dynamic)


def named(changes,dates,sol,fee):
    uncharged=sum(changes)
    n=len(changes)
    net=[v-2*fee for v in changes]
    total=sum(net)
    funded=replay(changes,dates,fee)
    reduced,after,decision=trim(changes,dates,fee)
    cut=replay(reduced,after,fee)
    cut_net=sum(reduced)-2*len(reduced)*fee
    require(total-max(0,max(net))==cut_net,"changed winner")
    require(funded["ending_cash"] in (None,START+total) and cut["ending_cash"] in (None,START+cut_net),
            "unfunded closing cash")
    purchases=(P+fee)*n
    proceeds=sum(P+x-fee for x in changes)
    require(proceeds-purchases==total==uncharged-2*n*fee,"cash reconciliation")
    return dict(fee=fee,n=n,arithmetic_net=total,arithmetic_purchases=purchases,
                arithmetic_proceeds=proceeds,wins=sum(x>0 for x in net),
                losses=sum(x<0 for x in net),flat=net.count(0),sol_net=sol-2*fee,
                funded=funded,best_positive=max(0,max(net)),removed_decision=decision,
                removed_net=cut_net,removed_n=len(after),removed_funded=cut)


def price(closed,sol_ratio):
    dates=[r.d for r in closed]
    rates,grid,rounding={},{},{}
    for b in range(51):
        changes=[prefee(r.ratio,b) for r in closed]
        sol=prefee(sol_ratio,b)
        diff=[prefee(round(r.ratio,12),b)-x for r,x in zip(closed,changes)]
        rounding[b]=dict(changed=sum(bool(x) for x in diff),delta=sum(diff),
                         max_error=max(map(abs,diff)))
        hist=calendar(changes,dates,sol)
        rates[b]=hist
        if b in DETAILS:
            grid[b]={}
            for f in FIXED:
                named_row=named(changes,dates,sol,f)
                grid[b][f]=named_row
                for caption,field in (("full","funded"),("omitted","removed_funded")):
                    cap=hist[caption]["budget"]["cap"]
                    if caption=="omitted" and named_row["removed_decision"] is None:
                        cap=hist["full"]["budget"]["cap"]
                    require((cap is not None and f<=cap)==(named_row[field]["ending_cash"] is not None),
                            "funding witness")
    return dict(rates=rates,named=grid,rounded_ratio_check=rounding,
                passive_ratio_hex=sol_ratio.hex(),trades=[
                [r.d,r.symbol,r.at,r.reason,r.entry_open.hex(),r.sale_open.hex(),r.ratio.hex(),
                 *(prefee(r.ratio,b) for b in DETAILS)] for r in closed])


def pairing(results):
    matched={}
    for group_rule in sorted({k.rsplit("|",1)[0] for k in results}):
        keys=[group_rule+"|"+w for w in ("validation","later")]
        if not all(k in results for k in keys):
            continue
        paired={}
        for b in range(51):
            comparison={}
            for mode in ("full","omitted"):
                states=[results[k]["rates"][b][mode] for k in keys]
                comparison[mode]={label:at_most(*(z[label]["cap"] for z in states))
                                      for label in ("cash","sol","joint","budget")}
                comparison[mode]["affordable_joint"]=at_most(*(z["affordable_joint"] for z in states))
                comparison[mode]["at_least_100"]=all(z["n"]>=100 for z in states)
            comparison["survives_removal"]=at_most(*(comparison[j]["affordable_joint"] for j in ("full","omitted")))
            paired[b]=comparison
        matched[group_rule]=paired
    return matched
