"""Only relative synthetic clocks. No external data interface."""
from collections import deque
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import json,runpy,sys
assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
SYMBOLS=('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
FEEDS=('kucoin','binance')
ARMS=tuple((f,m) for f in FEEDS for m in (0,200))
WARM=168
BLOCK=13*7*24
END=4*BLOCK
ZERO=D(0)
EVENT=tuple('d symbol hours feed micro status net'.split())


def pinned(path,pin):
    data=path.read_bytes()
    if sha256(data).hexdigest()!=pin:
        raise ValueError('Unapproved input '+path.name)
    return data


def require_hold():
    pinned(HERE/'Protocol.md','e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5')
    info=json.loads(pinned(LAB/'live33/dataset/next/Prospective.json',
        '9024aba2e51bd267f7e68d351aa324946760ad0c9657eaba2b7a140741ef56af'))
    c=info['calendar']
    assert info['status']=='HOLD' and info['utc_first_date'] is None
    assert all(x is False for x in info['authority'].values())
    assert info['verified_future_records']==info['fresh_sale_credit']==0
    assert tuple(info['feeds'])==FEEDS and tuple(info['symbols'])==SYMBOLS
    assert (c['warmup_consecutive_hours'],c['decision_days']*24,c['review_times'])==(WARM,END,END//6)
    assert c['unique_hourly_records']==(END+WARM)*14 and not c['reset_between_blocks']
    assert info['bar']['first_receipt_seconds_after_close_inclusive']==[0,1800]
    assert info['clock']['decision_minutes_after_D']==30


require_hold()
src=LAB/'relay128/ideas/retest/primary.py'
pinned(src,'6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8')
with localcontext():
    E=runpy.run_path(str(src))
terms=json.loads(pinned(LAB/'teams/quantity_hold/Rules.json','92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e'))
RULES={s:E['rules'](terms[s]) for s in SYMBOLS}
CHOOSE=runpy.run_path(str(HERE/'residual/signal.py'))['choose']
PARSE=runpy.run_path(str(HERE/'residual/custody.py'))['parse']


def admissible(d,h,end=END):
    return d+1+h<end


def endpoint(reviews,records,cash):
    if [v['d'] for v in reviews]!=list(range(0,END,6)):
        raise ValueError('incomplete reviews')
    admitted={v['d']:v for v in reviews if v['status']=='admitted'}
    groups={d:{} for d in admitted}
    for row in records:
        d=row['d']
        arm=row['feed'],row['micro']
        if d not in admitted or arm not in ARMS or arm in groups[d]:
            raise ValueError('unknown appointment or duplicate arm')
        signal=row['symbol'],row['hours']
        if any(admitted[d][f]!=signal for f in FEEDS) or row['status'] not in ('sold','open_refusal'):
            raise ValueError('wrong signal or incomplete record')
        groups[d][arm]=row
    lower=[ZERO]*4
    strongest=[ZERO]*4
    counts=[0]*4
    for d,legs in groups.items():
        if legs.keys()!=set(ARMS):
            raise ValueError('absent appointment or arm')
        j=d//BLOCK
        worst=min(r['net'] for r in legs.values())
        lower[j]+=worst
        strongest[j]=max(strongest[j],worst)
        counts[j]+=int(all(r['status']=='sold' for r in legs.values()))
    protected=tuple(a-b for a,b in zip(lower,strongest,strict=True))
    passed=all(v>0 and n>=25 for v,n in zip(protected,counts,strict=True))
    check=runpy.run_path(str(HERE/'critic/endpoint.py'))['check']
    assert check([{k:r[k] for k in EVENT} for r in records])==(passed,tuple(lower),tuple(counts))
    assert runpy.run_path(str(HERE/'critic/books.py'))['books'](records,cash)
    return dict(passed=passed,floors=tuple(lower),counts=tuple(counts),
                strongest=tuple(strongest),protected=protected)


class Paper:
    def __init__(self):
        self.cash={a:D(8) for a in ARMS}
        self.log=[]
        self.legs=[]
        self.open={}
        self.until=-1
        self.history={f:deque(maxlen=WARM) for f in FEEDS}

    def review(self,d):
        choices={f:CHOOSE(tuple(self.history[f])) for f in FEEDS}
        row=dict(d=d,known_by=3600*d+1800,**choices)
        symbol,h=choices[FEEDS[0]]
        if len(set(choices.values()))!=1:
            status='disagree'
        elif not symbol:
            status='blank'
        elif d<=self.until:
            status='reserved'
        elif not admissible(d,h):
            status='late'
        else:
            assert not self.open
            caps={a:min(D('.62'),self.cash[a]/10) for a in ARMS}
            close={a:self.history[a[0]][-1][SYMBOLS.index(symbol)] for a in ARMS}
            row['prior_ok']=tuple(E['fit'](caps[a],close[a],RULES[symbol],a[1]) is not None for a in ARMS)
            if not all(row['prior_ok']):
                status='prior_refusal'
            else:
                status='admitted'
                self.until=d+1+h
                for f,m in ARMS:
                    leg=dict(d=d,symbol=symbol,hours=h,feed=f,micro=m,status='pending',
                             net=None,cap=caps[f,m],entry=d+1,exit=None,units=ZERO,
                             buy=ZERO,sell=ZERO,debit=ZERO,credit=ZERO,reason='')
                    self.legs.append(leg)
                    self.open[f,m]=leg
        self.log.append(dict(**row,status=status))

    def handle(self,arm,t,bar):
        leg=self.open[arm]
        e=leg['entry']
        expiry=e+leg['hours']
        if t<e:
            return
        assert t<=expiry
        opening,low,close=bar
        m=arm[1]
        spec=RULES[leg['symbol']]
        if t==e:
            ticket=E['fit'](leg['cap'],opening,spec,m)
            if ticket is None:
                leg.update(reason='open',status='open_refusal',net=ZERO)
                del self.open[arm]
                return
            leg.update(status='held',**ticket)
            self.cash[arm]-=leg['debit']
            assert self.cash[arm]>=0
        assert leg['status']=='held'
        barrier=leg['buy']*D('.85')
        if t==expiry:
            raw,reason=opening,'time'
        elif low<=barrier:
            raw,reason=min(opening,barrier),'stop'
        else:
            E['proceeds'](leg['units'],close,spec,m)
            return
        sale,credit=E['proceeds'](leg['units'],raw,spec,m)
        leg.update(sell=sale,credit=credit,net=credit-leg['debit'],exit=t,status='sold',reason=reason)
        self.cash[arm]+=credit
        del self.open[arm]

    def result(self,t,errors=()):
        withheld=bool(errors)
        if not withheld:
            assert not self.open and t==END
        return dict(synthetic=True,real_authority=False,fresh_sales=0,withheld=withheld,
                    at_hour=t,causes=tuple(errors),reviews=self.log,records=self.legs,
                    unresolved=tuple(self.open),retained_cash=self.cash,
                    outstanding=sum((r['debit'] for r in self.open.values()),ZERO),
                    result=None if withheld else endpoint(self.log,self.legs,self.cash))


def challenge(frames, *, synthetic):
    """Consume synthetic batches in chronology. Each hour is observed only after the close."""
    require_hold()
    if synthetic is not True:
        raise ValueError('Synthetic fixtures only. All real observations remain blocked.')
    with localcontext() as c:
        c.prec=60
        paper=Paper()
        stream=iter(frames)
        for t in range(-WARM,END):
            try:
                rows=next(stream)
            except StopIteration:
                return paper.result(t,['missing frame'])
            valid,issues=PARSE(t,rows)
            errors=list(issues)
            # Retain observed peers and prior debits, even on an invalid frame.
            for arm,leg in tuple(paper.open.items()):
                bar=valid.get((arm[0],leg['symbol']))
                if bar is not None:
                    try:
                        paper.handle(arm,t,bar)
                    except E['Unpriced']:
                        errors.append('unpriced mark or sale '+arm[0]+'/'+str(arm[1]))
            if errors:
                return paper.result(t,errors)
            for f in FEEDS:
                paper.history[f].append(tuple(valid[f,s][2] for s in SYMBOLS))
            d=t+1
            if 0<=d<END and d%6==0:
                paper.review(d)
        sentinel=object()
        if next(stream,sentinel) is not sentinel:
            return paper.result(END,['extra frame'])
        return paper.result(END)
