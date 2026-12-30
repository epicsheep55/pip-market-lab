"""One position, using only the last available close for each decision."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixed import *
class Absent(Exception):
    def __init__(self,t,what,debit=D(0)):
        self.t=t
        self.what=what
        self.debit=debit
        super().__init__(v.iso(t),what)
def bar(series,t,why,debit=D(0)):
    if (j:=series.get(t))is None:raise Absent(t,why,debit)
    return j
def gross_price(level,q,rule,t,which,debit):
    px=v.ticked(level,rule,10,False)
    if v.bounds(rule,px,q,False):
        raise Absent(t,which,debit)
    return px
def proceeds(level,q,rule,t,which,debit,add):
    px=gross_price(level,q,rule,t,which,debit)
    return px,px*q*(1-v.FEE)-add
def initial(market,rule,k,funds,cache):
    a,m,stamp,s=k
    cap=v.terms(funds)
    qkey=k if cap==TICKET else k+(cap,)
    if qkey in cache:return cache[qkey]
    seq=market[s]
    d=v.epoch(stamp)
    e=d+v.H
    extra=D(m)/1000000
    c=bar(seq,d-v.H,'prior_close').c
    if not module['fit'](funds,c,rule,extra):
        res=('close',None,'computed')
    elif (t:=module['fit'](funds,bar(seq,e,'entry_open').o,rule,extra))is None:
        res=('open',None,'computed')
    else:
        assert v.FLOOR<=t.principal<t.debit<=cap
        j,kind,raw,sell,missing=v.sale(market,s,e,e+DAY,t,rule,10,False,False,funds-t.debit,v.Decline())
        if not sell or missing:raise Absent(j,kind if not sell else 'first_day_mark',t.debit)
        assert kind in ('time','stop') and e<=j<=e+DAY
        credit=t.units*sell*(1-v.FEE)-extra
        record=(v.iso(e),v.iso(j),kind,t.units,t.price,sell,t.debit,credit,credit-t.debit,t.units*(raw-seq[e].o))
        integrity(record,stamp,m)
        res='ok',record,'computed'
    cache[qkey]=res[0],res[1],'shared_day'
    return res
def further(series,rule,x,first,end,events):
    opened,exited,reason,q,buy,sell,debit,credit,net,gross=first
    e=v.epoch(opened)
    when=e+DAY
    assert e<=v.epoch(exited)<=when<end
    if reason=='stop':return first
    assert reason=='time'and when==v.epoch(exited)
    last=debit
    limit=buy*v.STOP
    renewals=0
    def record(i,why,raw):
        sell,amount=proceeds(raw,q,rule,i,'sale',debit,x)
        return (opened,v.iso(i),why,q,buy,sell,debit,amount,amount-debit,q*(raw-bar(series,e,'entry_open').o))
    while True:
        check=when-2*v.H
        observation=bar(series,check,'renewal_close',debit).c
        _,estimate=proceeds(observation,q,rule,check,'renewal_lot',debit,x)
        action=('horizon' if when+DAY>=end else 'flat_or_down' if estimate<=last else 'extend')
        events.append(dict(close_hour=v.iso(check),decision_utc=v.iso(when-v.H),scheduled=v.iso(when),
                    close=observation,estimate=estimate,threshold=last,action=action))
        if action!='extend':
            return first if renewals==0 else record(when,'time',bar(series,when,'final_open',debit).o)
        renewals+=1
        last=estimate
        # When a position is renewed, the former expiry is a holding hour with an active stop.
        for t in range(when,when+DAY,v.H):
            hour=bar(series,t,'extra_hold',debit)
            if hour.l<=limit:return record(t,'stop',min(limit,hour.o))
            gross_price(hour.c,q,rule,t,'extra_mark',debit)
        when+=DAY
        assert when<end
