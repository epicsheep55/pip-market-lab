"""PIP-153 research only. Exact fractions, integer microdollars, no service imports."""
from collections import Counter
from fractions import Fraction as F
from itertools import accumulate

START=8_000_000
STAKE=620_000
MINIMUM=5_000_000
COSTS={"standard":(20,3100),"stress":(50,6200)}


def series(daily):
    bars=[(day, F(o), F(h), F(l), F(c)) for day,o,h,l,c in daily]
    prefix=list(accumulate((q[4] for q in bars),initial=F(0)))
    def difference(i):  # closes strictly before the opening of day i
        return 5*(prefix[i]-prefix[i-20])-2*(prefix[i]-prefix[i-50])
    output=[]
    for i,(day,o,h,l,c) in enumerate(bars):
        if i<51:
            continue
        prior,now=difference(i-1),difference(i)
        signal="up" if prior<=0<now else "down" if prior>=0>now else "flat"
        output.append((day,o,h,l,c,signal))
    return output


def settled(price,entry,bp,fee):
    bruto=F(STAKE)*price/entry
    proceeds=int(bruto * F(10000-bp,10000)**2)
    net=proceeds-STAKE-2*fee
    return net,int(bruto)-STAKE,proceeds


def drawdown(marks):
    peak=START
    peak_day="initial"
    minimum=F(0)
    report=dict(peak_day=peak_day,peak=peak,trough_day=None,trough=peak,recovery=None)
    for date,value in marks:
        if value>peak:
            peak,peak_day=value,date
        loss=F(value-peak,peak)
        if loss<minimum:
            minimum=loss
            report.update(peak_day=peak_day,peak=peak,trough_day=date,trough=value)
    if minimum<0:
        report['recovery']=next((d for d,v in marks if d>report["trough_day"] and v>=report["peak"]),None)
    report["signed_percent"]=round(100*float(minimum),8)
    return report


def replay(rows,year,case,rule):
    bp,fee=COSTS[case]
    hold=rule=="hold"
    cash=START
    ticket=None
    events=[]
    daily=[]
    n_day=n_night=refused=0
    count=Counter()
    for i,(day,o,h,l,c,indicator) in enumerate(rows):
        date=day.isoformat()
        signal="flat" if hold else indicator
        count[signal]+=1
        entered=0
        reason="none"
        px=None
        if ticket is not None:
            trigger=ticket[1]*F(85,100)
            if not hold and o<=trigger:
                reason,px=("gap" if o<trigger else "stop"),o
            elif signal=="down":
                reason,px="cross",o
        elif (hold and i==0) or signal=="up":
            if STAKE+2*fee>min(820_000,cash//10):
                refused+=1
            else:
                ticket=(date,o,cash)
                entered=1
        if ticket is not None:
            n_day+=1
            opened,entry,before=ticket
            assert before==cash
            stop=entry*F(85,100)
            if px is None and not hold and l<=stop:
                reason,px="stop",stop
            if px is None and i==len(rows)-1:
                reason,px="end",c
            if px is not None:
                net,gross,proceeds=settled(px,entry,bp,fee)
                cash+=net
                events.append(dict(entry_date=opened,exit_date=date,reason=reason,
                     entry_px=str(entry),exit_px=str(px),gross=gross,net=net,
                     proceeds=proceeds,cost=gross-net,ending=cash,below_15_price=px<stop,
                     below_15_net=net*100 < -15*STAKE,below_min_sale=gross+STAKE<MINIMUM))
                ticket=None
                assert cash>=0
        if ticket is None:
            equity=cash
        else:
            n_night+=1
            equity=cash+settled(c,ticket[1],bp,fee)[0]
        daily.append((year,case,rule,date,signal,entered,reason,equity,cash))
    assert ticket is None and cash==START+sum(t["net"] for t in events)
    net=cash-START
    top=max([0]+[t["net"] for t in events])
    summary=dict(year=year,case=case,rule=rule,days=len(rows),basis_points=bp,fixed=fee,
            buys=len(events),closed=len(events),wins=sum(t["net"]>0 for t in events),
            losses=sum(t["net"]<0 for t in events),ties=sum(t["net"]==0 for t in events),
            net=net,gross=sum(t["gross"] for t in events),cost=sum(t["cost"] for t in events),
            best_gain=top,net_without_best=net-top,ending=cash,
            max_drawdown=drawdown([(row[3],row[7]) for row in daily]),
            exposed_days=n_day,held_at_close_days=n_night,
            up=count["up"],down=count["down"],denied=refused,missing_exits=0,
            price_breach=sum(t["below_15_price"] for t in events),
            net_breach=sum(t["below_15_net"] for t in events),
            below_min_buys=len(events),below_min_sales=sum(t["below_min_sale"] for t in events),
            exits={k:sum(t["reason"]==k for t in events) for k in ("cross","stop","gap","end")})
    assert summary["gross"]==summary["cost"]+net and sum(t[5] for t in daily)==len(events)
    assert summary["wins"]+summary["ties"]+summary["losses"]==len(events)
    return summary,events,daily


def portfolio(days):
    all_days=series(days)
    summaries=[]
    ledger=[]
    paths=[]
    tests={}
    for year,expected in ((2024,366),(2025,365),(2026,334)):
        period=[row for row in all_days if row[0].year==year]
        assert len(period)==expected
        block={}
        for case in COSTS:
            for rule in ("sma","hold"):
                summary,orders,marks=replay(period,year,case,rule)
                block[case,rule]=summary
                summaries.append(summary)
                ledger.extend([dict(year=year,case=case,rule=rule,**t) for t in orders])
                paths.extend(marks)
        a=block["standard","sma"]
        b=block["standard","hold"]
        s=block["stress","sma"]
        tests[str(year)]=dict(hundred=a["closed"]>=100 and s["closed"]>=100,
              beats_cash=a["net"]>0,beats_hold=a["net"]>b["net"],
              removed_beats_both=a["net_without_best"]>max(b["net"],0),
              stress_positive=s["net"]>0,complete=not a["missing_exits"]+s["missing_exits"],
              fits_observed_minimum=STAKE>=MINIMUM)
    return summaries,ledger,paths,tests
