"""Separate Time Machine replays priced at the actually observed eight-dollar input."""
from __future__ import annotations
from decimal import Decimal as D
from eight_read import capture,assess,base,POLICIES,HORIZONS,pair_quote,market_key,fail_unless
from cash_forecast import (prior,projections,histories,sequence_data,seeded,
                          summarize,text_verdicts,costs)
from strategy import SPLITS
from records import ROOT,load
import time

def additional_labels(n,seen,now):
    if not 1<=n<=4 or now<SPLITS[n]:raise ValueError("cohort not closed")
    earlier,later=SPLITS[n-1:n+1]
    all_bars=histories()
    existing={market_key(r)for r in seen}
    results=[]
    for t in capture(now).tickets.values():
        r=t["row"]
        if not earlier<=r["at"]<later:continue
        key=market_key(r)
        cutoff=int(r["at"]//300)*300
        if key in existing:continue
        if any(cutoff<=ts<=now and cutoff-300 in data for ts,data,digest in all_bars.get(key,[])):continue
        existing.add(key)
        results.append(r)
    return results

def projection(observed,t,policy):
    """Setup affects final cash once. The separate token basis alone triggers its stop."""
    r=t["row"]
    q=pair_quote(t["pair"],r,t["decimals"])
    fail_unless(q is not None and q.principal_raw==t["principal"],"missing exact principal")
    if not t["policies"][policy]["accepted"]:return
    b=base(observed.origin,t["rate"]["sol"])
    _,x,setup=assess(b,r,q.principal_raw,t["at"],policy,q)
    factor=float((D(q.buy_min_raw)/D(10)**q.decimals)*D(str(r["price"]))*1_000_000/q.principal_raw)
    debit=x.basis_usd
    # The pure simulation adds 'fee' only at settlement, never to its stop level.
    end=x.exit_fee_usd+setup
    sale=D(q.reverse_min_raw)/1_000_000
    return dict(room=True,principal=q.principal_raw/1e6,debit=float(debit),fee=float(end),
            setup=float(setup),sale_fee=float(x.exit_fee_usd),immediate_min_usd=float(sale),
            mark_factor=factor,entry_floor=x.reverse_floor_raw/1e6,
            break_even_pct=float(100*((debit+end)/sale-1)))

def forecasts(stamp,observed=None):
    z=capture(stamp)if observed is None else observed
    items=[("eight",t["row"],t["selected"],[])for t in z.tickets.values() if t["saved"]<=stamp]
    data=histories()if items else {}
    runs=projections(data,items,stamp)
    details=[]
    for record in runs:
        cutoff=record["cutoff"]
        for case in record["cases"]:
            k=case["cycle"],record["mint"]
            t=z.trials[k]
            r=t["row"]
            bars,ref=prior(data,r,stamp)
            fail_unless(ref==record["source"]and int(r["at"]//300)*300==cutoff,"lookahead cutoff")
            if bars:fail_unless(max(bars)+300<=r["at"],"open candle")
            prices={p:value for p in POLICIES if (value:=projection(z,t,p))is not None}
            case["prices"]=prices
            for h in HORIZONS:
                m=record["runs"].get(str(h))
                if not m:continue
                ratios,actual=sequence_data(bars,cutoff,h//5)
                draws=seeded(ratios,h//5,m)
                for p,sizing in prices.items():
                    hyp=costs(draws,sizing,sizing["mark_factor"])
                    hist=costs(actual,sizing,sizing["mark_factor"])
                    details.append(dict(cycle=k[0],token=r["label"],at=r["at"],minutes=h,policy=p,
                        break_even_pct=sizing["break_even_pct"],simulated=hyp,prior=hist,
                        strong=bool(hyp.get("eligible")and hist.get("eligible")and hist["scenarios"]>=20
                            and min(hyp["one_percent"],hist["one_percent"])>0)))
                    case["cash"].setdefault(str(h),{})[p]=dict(simulated=hyp,consecutive=hist)
    rollup=summarize(runs)
    rollup.pop("exact")
    rollup.update(calculations=len(details),both_positive=sum(d["strong"]for d in details))
    return dict(summary=rollup,records=runs,diagnostics=details)
