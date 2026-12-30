"""One retrospective sensitivity of the stored purchase calendar. No network."""
from __future__ import annotations
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext, ROUND_CEILING, ROUND_FLOOR
from datetime import UTC, datetime
from itertools import product
from statistics import median
from pathlib import Path
from dataclasses import dataclass
from functools import lru_cache
import sys,csv
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import HERE, BARS, OLD, symbols, audit, pin, save, load

getcontext().prec=60
H=3600
def stamp(s):return int(datetime.fromisoformat(s).timestamp())
def fmt(t):return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%dT%H:%MZ')
def rows(path):
    with path.open('r',encoding='utf8',newline='')as file:return list(csv.DictReader(file))
def bars(symbol):
    candles={}
    for r in rows(BARS/(symbol+'.csv')):
        t=int(r['epoch'])
        assert t%H==0 and t not in candles
        o,h,l,c=(D(r[k])for k in ('open','high','low','close'))
        assert 0<l<=min(o,c)<=max(o,c)<=h
        candles[t]=(o,l,c)
    assert set(candles)==set(range(stamp('2025-07-25T00:00Z'),stamp('2026-12-28T00:00Z'),H))
    return candles
def raw_prices():
    return {s:bars(s) for s in symbols}

@dataclass(frozen=True)
class Fill:
    buy:D
    units:D
    debit:D
    exit:int
    sale:D
    credit:D
    stopped:bool
    @property
    def net(self):return self.credit-self.debit

FEE=D('0.001')
STOP=D('.85')
UNIT=D('.62')
MIN=D('.42')
REQUIRED=D('6.20')
BASE=D('8')
ONE=D(1)
RATES=(10,40)
def calculator(history,rules):
    @lru_cache(None)
    def reprice(t,sym,bp):
        b=history[sym]
        r=rules[sym]
        impact=D(bp)/10000
        def price(ref,buy):
            move=ONE+impact if buy else ONE-impact
            n=(ref*move/r['tick']).to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR)
            return n*r['tick']
        def possible(units,px):
            return (r['minimum']<=units<=r['maximum'] and units%r['step']==0 and
                    max(r['min_funds'],r['quote_min'])<=units*px<=r['quote_max'])
        for reference in (b[t-H][2],b[t+H][0]):
            buy=price(reference,True)
            size=UNIT//(buy*(ONE+FEE)*r['step'])*r['step']
            debit=size*buy*(ONE+FEE)
            assert debit<=UNIT<debit+buy*r['step']*(ONE+FEE)
            if not (possible(size,buy) and size*buy>=MIN and possible(size,price(buy*STOP,False))):
                return None
        expiry=t+25*H
        for u in range(t+H,expiry+H,H):
            opening,low,_=b[u]
            if u==expiry or low<=buy*STOP:
                ref=opening if u==expiry else min(opening,buy*STOP)
                px=price(ref,False)
                if not possible(size,px):
                    raise ValueError('unpriced sale')
                return Fill(buy,size,debit,u,px,size*px*(ONE-FEE),u<expiry)
        raise AssertionError('no exit')
    return reprice

def replicate(price):
    ledgers=rows(OLD/'Sales.csv')
    slots={}
    for bp in RATES:
        events=sorted([r for r in ledgers if r['case']==f'all/{bp}/lot'],key=lambda x:x['decision_utc'])
        assert len(events)==266
        cash=BASE
        busy=0
        order=[]
        for i,r in enumerate(events):
            t=stamp(r['decision_utc'])
            s=r['symbol']
            assert t>busy and t%(6*H)==0 and r['entry_utc']==fmt(t+H) and D(r['cap'])==UNIT and cash>=REQUIRED
            value=price(t,s,bp)
            assert value is not None
            busy=value.exit
            assert r['exit_utc']==fmt(busy) and r['reason']==('stop' if value.stopped else 'time')
            assert all(getattr(value,k)==D(r[k])for k in ('buy','units','sale','debit','credit','net'))
            cash+=value.net
            assert cash==D(r['settled'])
            order.append((t,s))
        slots[bp]=order
    assert slots[10]==slots[40]
    return slots[10]

def assign(slots,price):
    by=defaultdict(list)
    for i,(t,_)in enumerate(slots):by[fmt(t+H)[:7]].append(i)
    def blocked(i):
        return (slots[i][0]+25*H >= stamp('2026-12-28T00:00Z') or
                i+1<len(slots) and slots[i][0]+25*H>=slots[i+1][0])
    records=[]
    reverse=slots.copy()
    counts=Counter()
    for month,indices in by.items():
        for j in range(0,len(indices),2):
            pair=indices[j:j+2]
            if len(pair)<2:why='odd'
            elif slots[pair[0]][1]==slots[pair[1]][1]:why='same'
            elif any(blocked(i)for i in pair):why='overlap'
            elif any(price(slots[i][0],slots[k][1],bp) is None
                     for i,k in (pair,pair[::-1])for bp in RATES):why='ineligible'
            else:
                why='varies'
                for i,k in (pair,pair[::-1]):
                    reverse[i]=(slots[i][0],slots[k][1])
            records.append(dict(month=month,slots=pair,why=why))
            counts[why]+=len(pair)
        assert sorted(slots[i][1] for i in indices)==sorted(reverse[i][1] for i in indices)
    assert sum(counts.values())==266
    return dict(by),reverse,dict(counts),records

def compare(slots,rev,price,months,bp,skip):
    alts=[slots,rev]
    p=[[price(t,s,bp) for t,s in a] for a in alts]
    table={}
    for month,ii in months.items():
        changed=[i for i in ii if slots[i]!=rev[i]]
        choices=[]
        for order in range(2):
            value=D(0)
            required=None
            busy=0
            entries=0
            for i in ii:
                if i==skip:continue
                t,s=alts[order][i]
                a=p[order][i]
                assert a is not None and busy<t
                if i+1<len(slots):assert a.exit<slots[i+1][0]
                busy=a.exit
                entries+=1
                need=REQUIRED-value
                required=need if required is None else max(need,required)
                value+=a.net
            choices.append((value,required,entries))
        x,y=choices
        assert x[2]==y[2] and x[2]>0
        table[month]=dict(indices=len(ii),entries=x[2],varies=len(changed),normal=str(x[0]),reverse=str(y[0]),
                           min_cash_normal=str(x[1]),min_cash_reverse=str(y[1]),difference=str(x[0]-y[0]))
    # There are at most 17 binary choices. Each path is a full uninterrupted account.
    accounts=[BASE]
    nr=1
    original=BASE
    risk=BASE
    for m,rec in table.items():
        next_accounts=[]
        nr*=2 if rec['varies'] else 1
        assert original>=D(rec['min_cash_normal'])
        original+=D(rec['normal'])
        for kind in (['normal','reverse']if rec['varies'] else ['normal']):
            required=D(rec['min_cash_'+kind])
            delta=D(rec[kind])
            for x in accounts:
                if x<required:continue
                risk=min(risk,REQUIRED+x-required)
                next_accounts.append(x+delta)
        accounts=next_accounts
    assert risk>=REQUIRED and accounts[0]==original
    missing=nr-len(accounts)
    def vs(bal):
        more=sum(end>bal for end in accounts)
        same=accounts.count(bal)
        fewer=len(accounts)-more-same
        return dict(above=more,equal=same,below=fewer,above_at_most=more+missing,below_at_most=fewer+missing)
    original_rows=[D(r['normal']) for r in table.values()]
    reversed_rows=[D(r['reverse']) for r in table.values()]
    end=dict(original=str(original),eligible_months=sum(bool(r['varies']) for r in table.values()),
             combinations=nr,fully_funded=len(accounts),not_funded=missing,min_prebuy_funded=str(risk),
             against_pip=vs(original),against_cash=vs(BASE),
             fully_funded_low=str(min(accounts)),fully_funded_high=str(max(accounts)),
             fully_funded_median=str(median(accounts)),
             full_median=None if missing else str(median(accounts)),
             ticket_mean=str(sum(original_rows+reversed_rows)/2),
             fixed_original=str(sum(original_rows)),fixed_opposite=str(sum(reversed_rows)),
             better_months=sum(D(r['difference'])>0 for r in table.values()),
             worse_months=sum(D(r['difference'])<0 for r in table.values()))
    return dict(aggregate=end,monthly=table)

def build():
    assert audit()==load(HERE/'Method.json')['program']
    rules={s:{k:D(v) for k,v in j.items()} for s,j in load(OLD/'Rules.json').items()}
    price=calculator(raw_prices(),rules)
    slots=replicate(price)
    by,rev,counts,groups=assign(slots,price)
    best=max(range(len(slots)),key=lambda i:price(*slots[i],10).net)
    assert slots[best]==(stamp('2025-10-01T12:00Z'),'ZEC')
    detail=[]
    for i,((t,s),(_,swap))in enumerate(zip(slots,rev)):
        d=dict(i=i,decision=fmt(t),name=s,other=swap)
        for bp in RATES:
            for k,v in [('normal',s),('reversed',swap)]:
                a=price(t,v,bp)
                d[f'{k}_{bp}']=[str(a.units),str(a.debit),fmt(a.exit),str(a.credit),str(a.net)]
        detail.append(d)
    cases={f'{bp}_{label}':compare(slots,rev,price,by,bp,skip)for bp in RATES for label,skip in [('all',None),('omit',best)]}
    assert audit()==load(HERE/'Method.json')['program']
    return dict(lock=pin(HERE/'Method.json'),slots=counts,best_index=best,best_varies=slots[best]!=rev[best],
                cases=cases),dict(groups=groups,details=detail)
if __name__=='__main__':
    out,slots=build()
    for f,record in [('Results.json',out),('Tickets.json',slots)]:
        path=HERE/f
        if sys.argv[1:]==['--write']:save(path,record)
        assert load(path)==record
        print(f,pin(path))
    print(out['slots'],'best varies',out['best_varies'])
    for group,record in out['cases'].items():print(group,record['aggregate'])
