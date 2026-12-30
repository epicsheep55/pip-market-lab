"""Chronological commitments and all-in cash accounting, independent of the ranking."""
from selection import require
from pricing import TICKET, BASE, CAP, gas, rounded


def settle(path, basis, policy, strict):
    missing=0
    signal=None
    at_signal=None
    cause="calendar"
    for j in range(1,14):
        change=path.profit(j,basis)
        if change is None:
            missing+=1
            if strict:
                return dict(outcome="missing_check", reason=path.quotes[j], gaps=missing, missing_at=j,
                            trigger=None, request=None, deadline=None, signal_change=None)
            continue
        state=path.pool.tape[j]
        # Compare the two sides at integer precision before any sale charges.
        stop=100*state.y*path.acquisition*path.prices[j] <= 85*basis*state.x*10**9
        if stop or (policy=="separate" and change>0):
            signal=j
            cause="stop" if stop else "gain"
            at_signal=change
            break
    commit=signal+2 if signal is not None else 15
    row=dict(trigger=cause,request=signal,deadline=commit,gaps=missing,signal_change=at_signal)
    gross=path.quotes[commit]
    if isinstance(gross,str):
        return dict(row,outcome="missing_sale",missing_at=commit,reason=gross)
    if signal is not None:
        require(61<=path.pool.times[commit]-path.pool.times[signal]<=179,"Bad exit delay")
    fee=gas(path.prices[commit])
    net=gross-fee
    return dict(row,outcome="sold",gross_usd=gross,exit_fee=fee,received=net,
                after=net-basis,missing_at=None)


def run_basket(paths,setup,cut,policy,coverage,passive):
    rate={"reuse":0,"new":2575,"october":5080}[setup]
    wrapped=False
    committed=[]
    available=BASE
    order=sorted(enumerate(paths,1),key=lambda item:(item[1].pool.times.get(0,10**6),item[0]))
    for rank,path in order:
        if isinstance(path.acquisition,str):
            committed.append(dict(rank=rank,outcome="no_entry",reason=path.acquisition))
            continue
        price=path.prices[0]
        fee=gas(price)
        bridge=0 if wrapped else rounded(price,rate*293)
        target=rounded(price,rate*(298 if path.pool.extended else 293))
        debit=TICKET+fee+bridge+target
        if debit+fee>min(CAP,available):
            committed.append(dict(rank=rank,outcome="no_entry",reason="capacity"))
            continue
        wrapped=True
        available-=debit
        decision=settle(path,debit,policy,coverage=="strict")
        committed.append(dict(rank=rank,basis=debit,locked=bridge+target,
                              buy_fee=fee,bridge=bridge,target=target,**decision))
    slots=sorted(committed,key=lambda row:row["rank"])
    filled=[row for row in slots if "basis" in row]
    closed=[row for row in filled if row["outcome"]=="sold"]
    unsettled=[row for row in filled if row["outcome"]!="sold"]
    purchased=sum(row["basis"] for row in filled)
    deposits=sum(row["locked"] for row in filled)
    unrealized_cost=sum(row["basis"] for row in unsettled)
    returned=sum(row["received"] for row in closed)
    changes=[row["after"] for row in closed]
    delta=sum(changes)
    cash=available+returned
    require(cash==BASE-purchased+returned==BASE+delta-unrealized_cost,"Cash reconciliation")
    terminal=None if unsettled else cash
    passive_cash=BASE+len(filled)*passive
    return dict(setup=setup,cut=cut,policy=policy,coverage=coverage,
                purchases=len(filled),sold=len(closed),open=len(unsettled),
                paid=purchased,locked=deposits,open_debits=unrealized_cost,received=returned,
                closed_change=delta,economic_closed=delta+sum(row["locked"] for row in closed),
                cash=cash,terminal=terminal,slots=slots,
                vs_cash=None if unsettled else cash-BASE,
                vs_passive=None if unsettled else cash-passive_cash,
                gain_count=sum(x>0 for x in changes),large_count=sum(x>=62_000 for x in changes),
                double_count=sum(x>=TICKET for x in changes),loss_count=sum(x<0 for x in changes),
                net_without_best=None if unsettled else delta-max([0,*changes]))


def paired(left,right):
    ranks=[a["after"]-b["after"] for a,b in zip(left["slots"],right["slots"],strict=True)
           if a["outcome"]==b["outcome"]=="sold"]
    if len(ranks)<3:
        return dict(matched=len(ranks),difference=None,without_best=None)
    require(sum(ranks)==left["terminal"]-right["terminal"],"Inconsistent paired gains")
    return dict(matched=3,difference=sum(ranks),without_best=sum(ranks)-max([0,*ranks]))


def original_check(prior, paths, cut, passive):
    # Every historical field from the previous reviewers' account outputs must agree.
    count=0
    for previous in prior["portfolios"]:
        if previous["cut"]!=cut:
            continue
        result=run_basket(paths,previous["setup"],cut,previous["policy"],previous["coverage"],passive)
        for key,value in previous.items():
            if key=="slots":
                continue
            require(result[key]==value,"Previous account totals")
        for old,now in zip(previous["slots"],result["slots"],strict=True):
            require(all(now.get(k)==v for k,v in old.items()),"Previous slot amount")
        count+=1
    require(count==8,"Historical check coverage")
    return count
