"""PIP-190. Exact bounds in microdollars on a fixed set of buys and sales."""
from collections import Counter
from evidence import START, MAX_ORDER, RATES, FEES, PHASES, BOUND, require, pre_fixed, read


def intersection(*bounds):
    return None if any(v is None for v in bounds) else min(bounds)


def profit(base,n):
    require(n>0,"closed sale count")
    return (base-1)//(2*n) if base>0 else None


def margin(base,n,sol):
    require(n>1,"comparison needs more than one sale")
    return intersection(profit(base,n),profit(base-sol,n-1))


def boundary(base,n,sol=None):
    def test(fee):
        active=base-2*n*fee
        return active if sol is None else min(active,active-(sol-2*fee))
    cap=profit(base,n) if sol is None else margin(base,n,sol)
    zero=test(0)
    if cap is None:
        require(zero<=0,"no profitable tick")
        return dict(cap=None,at_zero=zero,at_cap=None,at_next=None)
    passed,failed=test(cap),test(cap+1)
    require(0<passed and failed<=0 and zero>=passed,"adjacent profit tick")
    return dict(cap=cap,at_zero=zero,at_cap=passed,at_next=failed)


def blocked(events,amounts,fee):
    """Stop before the first unaffordable purchase. Never apply future proceeds to it."""
    cash=START
    for j,(trade,change) in enumerate(zip(events,amounts,strict=True)):
        required=trade["principal"]+2*fee
        available=min(820000,cash//10)
        if required>available:
            return dict(index=j,decision=trade["decision"],cash=cash,required=required,available=available)
        cash+=change-2*fee
        require(cash>=0,"debited cash")
    return None


def budget(events,amounts):
    require(len(events)>0,"nonempty budget path")
    prefix=0
    limit=None
    for j,(r,v) in enumerate(zip(events,amounts,strict=True)):
        p=r["principal"]
        require(420000<=p<=620000 and p%10000==0,"stake step")
        allowed=min((820000-p)//2,(START+prefix-10*p)//(20+2*j))
        limit=allowed if limit is None else min(limit,allowed)
        prefix+=v
    if limit<0:
        failure=blocked(events,amounts,0)
        require(failure is not None,"zero budget failure")
        return dict(cap=None,first_failed_fee=0,first_block=failure)
    require(blocked(events,amounts,limit) is None,"cash at budget cap")
    failure=blocked(events,amounts,limit+1)
    require(failure is not None,"cash one tick over budget")
    return dict(cap=limit,first_failed_fee=limit+1,first_block=failure)


def cut_winner(events,amounts):
    best=max(0,max(amounts))
    if not best:
        return None,0,events,amounts
    i=amounts.index(best)
    return i,best,events[:i]+events[i+1:],amounts[:i]+amounts[i+1:]


def limits(events,amounts,sol):
    n=len(amounts)
    total=sum(amounts)
    solo=boundary(total,n)
    joint=boundary(total,n,sol)
    funding=budget(events,amounts)
    funded=intersection(joint["cap"],funding["cap"])
    if funded is not None:
        require(blocked(events,amounts,funded) is None and total-2*n*funded>max(0,sol-2*funded),"joint funding")
        require(blocked(events,amounts,funded+1) is not None or total-2*n*(funded+1)<=max(0,sol-2*(funded+1)),
                "funded cap next tick")
    return dict(n=n,base=total,cash=solo,cash_and_sol=joint,funding=funding,
                funded_cash_cap=intersection(solo["cap"],funding["cap"]),funded_joint_cap=funded)


def at_rate(key,bp,events,hold):
    prices=[pre_fixed(r["principal"],float.fromhex(r["ratio_hex"]),bp) for r in events]
    sol=pre_fixed(MAX_ORDER,hold,bp)
    i,best,trimmed,trim_values=cut_winner(events,prices)
    full=limits(events,prices,sol)
    trim=limits(trimmed,trim_values,sol)
    require(trim["base"]==full["base"]-best,"trim sensitivity")
    row=dict(key=key,bp=bp,n=len(prices),base=full["base"],best=best,sol=sol,
             cap=full["cash"]["cap"],trim_cap=trim["cash"]["cap"],joint_cap=full["cash_and_sol"]["cap"],
             trim_joint_cap=trim["cash_and_sol"]["cap"],budget_cap=full["funding"]["cap"])
    proof=dict(key=key,bp=bp,sol=sol,best=best,removed_decision=events[i]["decision"] if i is not None else None,
               original=full,trim=trim)
    cases=[]
    if bp in RATES:
        require(prices==[r[f"base_{bp}"] for r in events],"per-sale prices")
        for fee in FEES:
            actual=[q-2*fee for q in prices]
            drop,gain,remaining,retained=cut_winner(events,actual)
            owned_net=sum(actual)
            test_net=sum(retained)
            stop=blocked(events,prices,fee)
            reduced=blocked(remaining,[v+2*fee for v in retained],fee)
            costs=sum(r["principal"]+fee for r in events)
            credits=sum(r["principal"]+price-fee for r,price in zip(events,prices,strict=True))
            changed=drop is not None
            require(owned_net==full["base"]-2*len(events)*fee==credits-costs,"funds")
            require((not changed or drop==i) and test_net==owned_net-gain,"winner order")
            require((stop is None)==(row["budget_cap"] is not None and fee<=row["budget_cap"]),"grid funding")
            test_cap=trim["funding"]["cap"] if changed else row["budget_cap"]
            require((reduced is None)==(test_cap is not None and fee<=test_cap),"trimmed funding")
            sol_net=sol-2*fee
            require(620000+2*fee<=min(820000,START//10),"SOL budget")
            for k,succeeds in (("cap",owned_net>0),("trim_cap",test_net>0),("joint_cap",owned_net>max(0,sol_net)),
                               ("trim_joint_cap",test_net>max(0,sol_net))):
                require((row[k] is not None and row[k]>=fee)==succeeds,"grid signs "+k)
            cases.append(dict(key=key,bp=bp,f=fee,n=len(events),base=full["base"],net=owned_net,
                      sol=sol_net,best=gain,trim_n=len(retained),trim_net=test_net,wins=sum(v>0 for v in actual),
                      losses=sum(v<0 for v in actual),flat=actual.count(0),debits=costs,credits=credits,
                      funded_cash=START+owned_net if stop is None else None,trim_funded_cash=START+test_net if reduced is None else None,
                      first_block=None if stop is None else stop["decision"],first_block_cash=None if stop is None else stop["cash"],
                      arithmetic_end=START+owned_net,fixed_total=2*fee*len(events),
                      proportional_total=sum(q["base_0"] for q in events)-full["base"],
                      wins_both=int(owned_net>max(0,sol_net)),trim_wins_both=int(test_net>max(0,sol_net)),
                      trim_first_block=None if reduced is None else reduced["decision"],sol_end=START+sol_net))
    return row,proof,cases


def pairs(proofs):
    proof={(r["key"],r["bp"]):r for r in proofs}
    eligible={key.rsplit("|",1)[0] for key,_ in proof if all((key.rsplit("|",1)[0]+"|"+phase,0) in proof for phase in PHASES)}
    groups=[]
    for combo in sorted(eligible):
        for b in range(51):
            left,right=(proof[combo+"|"+phase,b] for phase in PHASES)
            d=dict(pair=combo,bp=b)
            for label,stem in (("original",""),("trim","trim_")):
                u,v=left[label],right[label]
                d[stem+"cap"]=intersection(u["cash"]["cap"],v["cash"]["cap"])
                d[stem+"joint_cap"]=intersection(u["cash_and_sol"]["cap"],v["cash_and_sol"]["cap"])
                d[stem+"budget_cap"]=intersection(u["funding"]["cap"],v["funding"]["cap"])
                d[stem+"funded_joint_cap"]=intersection(u["funded_joint_cap"],v["funded_joint_cap"])
                d[stem+"at_least_100"]=min(u["n"],v["n"])>=100
                d[stem+"qualifying_cap"]=d[stem+"funded_joint_cap"] if d[stem+"at_least_100"] else None
            d["with_best_test_cap"]=intersection(d["qualifying_cap"],d["trim_qualifying_cap"])
            groups.append(d)
    return groups


def summarize(inventory,books,sales,grid,envelope,proofs,joint):
    coverage={}
    for period in PHASES:
        records=[v for v in inventory.values() if v["phase"]==period]
        classes=Counter(v["status"] for v in records)
        coverage[period]=dict(classification=dict(classes),
                counts={k:sum(v[k] for v in records) for k in ("scheduled","closed","prefix","canceled","unresolved","stops","worse_opens")},
                eligible_sales=sum(v["closed"] for v in records if v["status"]=="ELIGIBLE"))
    earlier=read(BOUND/"Bounds.json")
    by_key={}
    for key,(events,_) in books.items():
        signed={}
        for label,b,fee in (("standard",20,3100),("higher",50,6200)):
            prev=earlier[key][label]
            row,=[r for r in grid if (r["key"],r["bp"],r["f"])==(key,b,fee)]
            require((prev["all_net"],prev["wins"],prev["losses"],prev["flat"])==
                    (row["net"],row["wins"],row["losses"],row["flat"]),"prior price summary")
            signed[label]=dict(original_net=row["net"],hindsight_max=prev["best_net"],hindsight_sales=prev["best_count"])
        by_key[key]=dict(prior=signed,stops=sum(e["reason"]=="stop" for e in events),
                         worse_open=sum(e["worse_open"] for e in events),n=len(events))
    aggregates={}
    for p in PHASES:
        totals=[]
        for b in RATES:
            for fee in FEES:
                rows=[r for r in grid if r["key"].endswith("|"+p) and r["bp"]==b and r["f"]==fee]
                totals.append(dict(bp=b,f=fee,accounts=len(rows),positive=sum(q["net"]>0 for q in rows),
                          joint=sum(q["wins_both"] for q in rows),budget_failures=sum(q["funded_cash"] is None for q in rows),
                          funded_joint=sum(q["funded_cash"] is not None and q["wins_both"]==1 for q in rows),
                          funded_joint_without_best=sum(q["trim_funded_cash"] is not None and q["trim_n"]>=100 and
                                    q["trim_wins_both"]==1 for q in rows)))
        aggregates[p]=totals
    both={}
    for name in sorted({p["pair"] for p in joint}):
        selected=[r for r in joint if r["pair"]==name]
        charges={}
        for label,b,f in (("free",0,0),("lower",10,310),("standard",20,3100),("higher",50,6200)):
            r,=[t for t in selected if t["bp"]==b]
            charges[label]={k:r[k] is not None and f<=r[k] for k in ("cap","joint_cap","qualifying_cap","with_best_test_cap")}
        both[name]=dict(named=charges,winning_basis_points_with_no_fixed={
                    k:[r["bp"] for r in selected if r[k] is not None]
                    for k in ("cap","joint_cap","qualifying_cap","trim_qualifying_cap","with_best_test_cap")})
    counts=dict(repeated_eligible_sales=len(sales),
                distinct_eligible_trades=len({(r["symbol"],r["entry"],r["sale"]) for r in sales}),
                distinct_eligible_entries=len({(r["symbol"],r["entry"]) for r in sales}),
                sizes=sorted({r["principal"] for r in sales}),named_grid=len(grid),rates=len(envelope),
                paired_rates=len(joint),proofs=len(proofs),
                defined_profits=sum(p[label][k]["cap"] is not None for p in proofs for label in ("original","trim")
                                    for k in ("cash","cash_and_sol")),
                undefined_profits=sum(p[label][k]["cap"] is None for p in proofs for label in ("original","trim")
                                      for k in ("cash","cash_and_sol")))
    return dict(units="integer microdollars, UTC seconds, whole basis points each way",coverage=coverage,counts=counts,
                eligible=by_key,by_period=aggregates,same_basket_and_rule=both)


def score(inventory,books):
    grid,envelope,proofs,sales=[],[],[],[]
    for key,(events,hold) in sorted(books.items()):
        sales.extend(events)
        for b in range(51):
            r,proof,cases=at_rate(key,b,events,hold)
            grid.extend(cases)
            envelope.append(r)
            proofs.append(proof)
    joint=pairs(proofs)
    summary=summarize(inventory,books,sales,grid,envelope,proofs,joint)
    return {"Coverage.json":inventory,"Sales.csv":sales,"Envelope.json":envelope,
            "Boundaries.json":proofs,"Grid.csv":grid,"Joint.json":joint,"Summary.json":summary}
