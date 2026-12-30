"""One PIP-446 account calculation. Reuse pinned 24h terms and cross-check executed stops."""
from collections import Counter, defaultdict
from decimal import Decimal as D
from pathlib import Path
import json, runpy, sys

HERE=Path(__file__).resolve().parent
meta=runpy.run_path(str(HERE/'freeze.py'))
LAB,I,BASE,H,GAP,START,END,FEEDS,stamp,read,load,sha,table,pack,emit=(
    meta[k] for k in 'LAB I BASE H GAP START END FEEDS stamp read load sha table pack emit'.split())

def market(seq):
    src=runpy.run_path(str(I/'round51/recovery/archive.py'))
    assert src['LAB']==LAB and src['U']==END and src['tests']()==7
    hours=defaultdict(dict)
    coverage={}
    for f in FEEDS:
        requests=[(s,t) for (w,feed),series in seq.items() if f==feed for t,s in series.items() if s]
        needs=src['project'](requests,1)
        assert needs=={(s,t+h*H) for s,t in requests if t+25*H<END for h in (-1,*range(1,26))}
        data,errors=src['inspect'](needs,src[f](needs))
        coverage[f]=dict(hours=len(data),requested=len(needs),**errors)
        for (s,t),(o,l,c) in data.items():
            hours[f,s][t]=dict(open=o,low=l,close=c)
        # The historical record must be complete before claiming comparable cash.
        if any(errors.values()) or needs!=data.keys():
            raise ValueError(('withheld price coverage',f,coverage[f]))
    return hours,coverage,src['PINS']

def price_key(r,cap):
    return r['feed'],int(r['micro']),r['decision'],r['symbol'],cap

def library(ledger,seq):
    wants={(f,stamp(t),s) for (w,f),series in seq.items() for t,s in series.items() if s}
    found={}
    for n,name in [(39,'Terms.csv'),(41,'retest/New.csv'),(47,'retest/New.csv'),(47,'Sales.csv')]:
        for row in read(I/f'round{n}'/name):
            if (row['feed'],row['decision'],row['symbol']) not in wants:
                continue
            key=price_key(row,D(row.get('cap','.62')))
            status=row.get('status','ok')
            assert status in ('ok','open','close')
            values={k:row[k] if k in ['entry','exit','reason'] else D(row[k]) for k in ledger.SOLD} if status=='ok' else None
            if key in found:
                assert found[key][:2]==(status,values)
            else:
                found[key]=status,values,'round'+str(n)
    return found

class Terms:
    def __init__(self,ledger,seq,book):
        self.ledger,self.book=ledger,book
        self.rules=load(LAB/'teams/quantity_hold/Rules.json')
        self.old=library(ledger,seq)
        self.cache={}
        self.used=Counter()

    def lookup(self,info,d,cap):
        key=price_key(info,cap)
        feed,fee,decision,sym,_=key
        assert decision==stamp(d)
        if key in self.cache:
            status,sale=self.cache[key]
            label='shared'
        elif key in self.old:
            status,sale,label=self.old[key]
        else:
            status,sale=self.ledger.evaluate(d,cap,self.rules[sym],self.book[feed,sym],fee)
            label='calculated'
        self.cache[key]=status,sale
        self.used[label]+=1
        return status,sale,label

    def validate(self):
        # Verify reused terms, all valid marks, first stop hour and skipped order chronology.
        # No later nomination, entry or balance is used in any pricing decision.
        for (f,m,date,s,cap),(status,sale) in self.cache.items():
            ledger=self.ledger
            d=ledger.epoch(date)
            tape=self.book[f,s]
            rule=ledger.rules(self.rules[s])
            if not ledger.fit(cap,tape[d-H]['close'],rule,m):
                assert (status,sale)==('close',None)
                continue
            entry=d+H
            raw_buy=tape[entry]['open']
            lot=ledger.fit(cap,raw_buy,rule,m)
            if not lot:
                assert (status,sale)==('open',None)
                continue
            assert status=='ok' and all(sale[k]==v for k,v in lot.items())
            barrier=lot['buy']*D('.85')
            stop=next((t for t in range(entry,entry+24*H,H) if tape[t]['low']<=barrier),None)
            end=stop or entry+24*H
            assert (sale['entry'],sale['exit'],sale['reason'])==(stamp(entry),stamp(end),'stop' if stop else 'time')
            raw=tape[end]['open']
            if stop:
                raw=min(raw,barrier)
            for t in range(entry,end,H):
                ledger.proceeds(lot['units'],tape[t]['close'],rule,m)
            assert ledger.proceeds(lot['units'],raw,rule,m)==(sale['sell'],sale['credit'])
            assert lot['units']*(raw-raw_buy)==sale['gross']
            assert sale['credit']-sale['debit']==sale['net']

    def raw(self,row):
        tape=self.book[row['feed'],row['symbol']]
        raw=tape[self.ledger.epoch(row['exit'])]['open']
        row['raw_buy']=tape[self.ledger.epoch(row['entry'])]['open']
        row['raw_sell']=min(raw,row['buy']*D('.85')) if row['reason']=='stop' else raw

def key(row):
    return row['window'],row['feed'],int(row['micro'])

def total(rows,field='net'):
    return sum((D(s[field]) for s in rows),D(0))

def case(ledger,terms,seq,prior,old,k,full):
    w,f,m=k
    start=START[w]
    base=dict(window=w,feed=f,micro=m)
    baseline=D(prior['cash'])
    assert total(old)+8==baseline and len(old)==int(prior['sales'])
    control=D(prior['daily']),D(prior['passive'])
    row,sold,review,issue=ledger.account(start,END,k,seq,control,terms)
    if issue:
        raise ValueError(('withheld comparison',issue,row['outstanding_debit'],row['remaining_cash']))
    assert row['outstanding_debit']==row['unresolved']==row['missing']==0
    for i,r in enumerate(review):
        t=start+i*6*H
        assert r['decision']==stamp(t) and r['symbol']==seq[t]
        r['source']=stamp(t-GAP) if t>=start+GAP else ''
        if i<28:
            assert r['status']=='blank' and not r['source']
            r['status']='unavailable'
    counts=Counter(r['status'] for r in review)
    statuses='unavailable blank busy late close open bought'.split()
    assert counts['unavailable']==28 and sum(counts[s] for s in statuses)==len(seq)
    assert [r['decision'] for r in review if r['status']=='bought']==[r['decision'] for r in sold]
    for s in sold:
        terms.raw(s)
    cash=row['cash']
    assert cash==8+total(sold)==8+total(sold,'credit')-total(sold,'debit')
    sensitivity=[s for s in old if s['decision']<stamp(start+GAP)]
    months=[]
    for month in sorted({stamp(d)[:7] for d in seq}):
        part=[s for s in sold if s['exit'].startswith(month)]
        comp=[s for s in old if s['exit'].startswith(month)]
        months.append(dict(**base,month=month,sales=len(part),net=total(part),
            prior_sales=len(comp),prior_net=total(comp),delta=total(part)-total(comp)))
    assert total(months,'delta')==cash-baseline
    choices=lambda xs:{(s['decision'],s['symbol']) for s in xs}
    repeats=len(choices(sold) & choices(full)) if w=='restart' else 0
    if w=='restart':
        index={(s['decision'],s['symbol']):s for s in full}
        for s in sold:
            if (s['decision'],s['symbol']) in index:
                match=index[s['decision'],s['symbol']]
                assert all(v==match[j] for j,v in s.items() if j not in ('window','settled'))
    summary=dict(**row,**{s:counts[s] for s in statuses},reviews=len(review),pending=0,
        nominations=sum(bool(s) for s in seq.values()),debit=total(sold,'debit'),credit=total(sold,'credit'),
        fixed=D(m)*len(sold)/500000,net=cash-8,prior=baseline,prior_sales=len(old),
        prior_first_week=len(sensitivity),prior_week_net=total(sensitivity),
        delta=cash-baseline,delta_less_prior_week=cash-baseline+total(sensitivity),
        shared_current=len(choices(old)&choices(sold)),repeat_full=repeats,
        no_month=cash-max([D(0)]+[r['net'] for r in months]),empty_months=sum(not r['sales'] for r in months),
        positive_months=sum(r['net']>0 for r in months),ahead_months=sum(r['delta']>0 for r in months))
    return summary,sold,review,months

def score(create=False):
    lock,seq=meta['freeze']()
    ref=runpy.run_path(str(HERE/'reference/check.py'))['verify']()
    prior={key(r):r for r in ref}
    old=read(BASE/'Sales.csv')
    ledger=runpy.run_path(str(HERE/'account/check.py'))['one_day']()
    assert ledger.HOLD==24*H and ledger.EXIT==25*H
    book,coverage,prices=market(seq)
    terms=Terms(ledger,seq,book)
    out={n:[] for n in ('Summary','Sales','Reviews','Monthly')}
    full={}
    for w in START:
        for f in FEEDS:
            for m in (0,200):
                k=w,f,m
                summary,sales,reviews,months=case(ledger,terms,seq[w,f],prior[k],
                    [s for s in old if key(s)==k],k,full.get((f,m),[]))
                if w=='full':
                    full[f,m]=sales
                for n,rows in zip(out,([summary],sales,reviews,months),strict=True):
                    out[n].extend(rows)
    terms.validate()
    assert list(map(len,(out['Summary'],out['Reviews'],out['Monthly'])))==[8,9744,80]
    assert len(terms.cache)+terms.used['shared']==sum(terms.used.values())
    assert sum(terms.used.values())==sum(r['close']+r['open']+r['bought'] for r in out['Summary'])
    hashes={n+'.csv':table(n+'.csv',rows,create) for n,rows in out.items()}
    a=out['Summary']
    count={k:sum(r[k] for r in a) for k in 'reviews nominations unavailable blank busy late close open sales stops missing unresolved pending repeat_full'.split()}
    exposures={(s['decision'],s['symbol']) for s in out['Sales']}
    doc=dict(study='PIP-446',decision='HOLD',history_only=True,independent_forward_sales=0,
        authorized=False,control='PIP-433 24h / PIP-388',fee_micro=[0,200],hold_hours=24,lag_hours=168,
        current_ahead=sum(r['delta']<0 for r in a),lag_ahead=sum(r['delta']>0 for r in a),
        ties=sum(r['delta']==0 for r in a),uniform_current_advantage=all(r['delta']<0 for r in a),
        current_ahead_less_first_week=sum(r['delta_less_prior_week']<0 for r in a),
        lag_above_start=sum(r['cash']>8 for r in a),distinct_decision_symbol_pairs=len(exposures),
        counts=count,term_sources=terms.used,unique_terms=len(terms.cache),freeze=lock,outputs=hashes,
        coverage=coverage,source_files=prices,accounts=a)
    emit('Result.json',pack(doc),create)
    return doc

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    res=score(bool(sys.argv[1:]))
    print(res['counts'],res['term_sources'],res['coverage'])
    for r in res['accounts']:
        print(*[r[k] for k in 'window feed micro sales stops cash prior delta delta_less_prior_week repeat_full'.split()])
