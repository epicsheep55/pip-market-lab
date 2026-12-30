"""Independent, artificial maximum-load and incompleteness controls. No IO here."""
from copy import deepcopy


def require(condition):
    if not condition:
        raise AssertionError("audit controls")


def fixture():
    cycles,details,requests = [],[],[]
    start=1_900_000_000_000_000
    origin=2**54+37
    tick=lambda x: origin+(x-start)*1000
    for pos in range(1,13):
        t=start+(pos-1)*30_000_000
        rows=[]
        cycles.append(dict(position=pos,screen_us=t-1,review_us=t+18_000_000,rows=rows))
        build=pos in (2,3,5,8,10,11)
        method="build" if build else "order"
        bps=75 if build else 74
        def dispatch(slot,kind,at):
            requests.append(dict(position=pos,slot=slot,kind=kind,us=at,ns=tick(at)))
        dispatch(0,"price",t)
        for slot,size in enumerate((500000,750000,820000),1):
            buy=t+(2*slot-1)*2_100_000
            sell=buy+2_100_000
            finish=sell+200_000
            first=1_000_000+slot
            second=size+pos
            def leg(amount,quoted,at):
                return dict(amount=amount,nominal=quoted,
                            minimum=(quoted*(10000-bps)+9999)//10000,
                            dispatch_us=at,dispatch_ns=tick(at),receipt_us=at+100_000,
                            receipt_ns=tick(at+100_000))
            dispatch(slot,"entry",buy)
            dispatch(slot,"sale",sell)
            entry=leg(size,first,buy)
            sale=leg(entry["minimum"],second,sell)
            a=dict(method=method,bps=bps,amount=size,event="pair",reason="observed",
                   begin_us=buy-50_000,buy_us=buy,sale_us=sell,finish_us=finish,
                   batch_us=2_350_000,pair_us=2_300_000,minimum=sale["minimum"],
                   exact_lot=True,checks_ok=True,fresh_now=False)
            rows.append(dict(slot=slot,coin=pos*10+slot,pool=pos*100+slot,amount=size,
                             selected=True,preflight=True,started=False,attempt=a))
            details.append(dict(position=pos,slot=slot,measures=dict(entry=entry,sale=sale),
                                begin_ns=tick(a["begin_us"]),finish_ns=tick(finish),
                                review_ns=tick(cycles[-1]["review_us"]),dispatches=2,
                                entry_bps=bps,sale_bps=bps))
    return cycles,details,requests


def check(audit):
    complete=fixture()
    base=audit(*complete)
    require(base["ok"] and base["complete"] and base["counts"]==dict(
            pairs=36,rows=36,failures=0,price=12,entry=36,sale=36))
    trials=0
    for field,value in (("coin",11),("preflight",False),("selected",False),
                        ("started",True),("amount",750000),("slot",None)):
        data=deepcopy(complete)
        data[0][4]["rows"][0][field]=value
        require(not audit(*data)["ok"])
        trials+=1
    for i in range(36):
        changed=deepcopy(complete)
        changed[1][i]["measures"]["sale"]["amount"]+=1
        require(not audit(*changed)["ok"])
        trials+=1
    # A missing position ends later assignment even if every later pair matches.
    rows,d,r=deepcopy(complete)
    rows[3].update(rows=None,screen_us=None,review_us=None)
    require(not audit(rows,[v for v in d if v["position"]!=4],[v for v in r if v["position"]!=4])["ok"])
    trials+=1
    # No independent record of a price start: deleting a whole optional price
    # leaves a longer but internally consistent gap. Preserve the limitation.
    rows,d,r=deepcopy(complete)
    del r[0]
    sparse=audit(rows,d,r)
    require(sparse["ok"] and sparse["counts"]["price"]==11)
    # Empty detail fields on an unresolved assigned row are inconclusive.
    rows,d,r=deepcopy(complete)
    rows[-1]["rows"][-1]["attempt"]=None
    d[-1]=dict(position=12,slot=3,measures=None)
    unresolved=audit(rows,d,r[:-2])
    require(unresolved["ok"] and not unresolved["complete"] and "assigned_outcome" in unresolved["unknown"])
    # Facts about purity of the amounts or costs do not belong in this check.
    rows,d,r=deepcopy(complete)
    rows[0]["rows"][0]["attempt"]["checks_ok"]=False
    require(audit(rows,d,r)["complete"])
    return dict(assigned_controls=36,maximum_requests=84,rejected_changes=trials,
                omitted_optional_price_undetectable=True,missing_result_unresolved=True,
                provider_check_and_scoring_outside_scope=True)
