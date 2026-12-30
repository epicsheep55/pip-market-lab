"""Final synthetic driver. Keep the original calculator for a preserved false-pass test."""
from decimal import Decimal,localcontext
from hashlib import sha256
from pathlib import Path
import json,runpy

HERE=Path(__file__).resolve().parent
DRIVER=HERE/'challenger.py'
assert sha256(DRIVER.read_bytes()).hexdigest()=='8f2af3cef0b4aef074e088558e8fd303e9605d9b52db0074e14d875420d9ff6f'
BASE=runpy.run_path(str(DRIVER))
FEEDS,SYMBOLS,END,WARM,ARMS,PARSE,E,admissible=(BASE[k] for k in
    ('FEEDS','SYMBOLS','END','WARM','ARMS','PARSE','E','admissible'))
BLOCK=BASE['BLOCK']


def seal(rows):
    """Fingerprint only. Synthetic observers cannot establish actual independent custody."""
    def exact(x):
        if type(x) is Decimal and x.is_finite():
            return {'decimal':str(x)}
        raise TypeError(type(x).__name__)
    payload=json.dumps(rows,separators=(',',':'),allow_nan=False,sort_keys=True,default=exact)
    return sha256(payload.encode('ascii')).hexdigest()


def require(condition,label):
    if not condition:
        raise ValueError(label)


def derive(rows):
    """Derive status in clock order. Do not trust the supplied disposition."""
    require(type(rows) is list and len(rows)==END//6,'incomplete review calendar')
    until=-1
    required={'d','known_by','kucoin','binance','status'}
    for d,r in zip(range(0,END,6),rows,strict=True):
        require(type(r) is dict and required<=r.keys(),'invalid review')
        require(type(r['d']) is int and r['d']==d,'wrong review time')
        require(type(r['known_by']) is int and r['known_by']==d*3600+1800,'wrong receipt bound')
        for f in FEEDS:
            pair=r[f]
            require(type(pair) is tuple and len(pair)==2,'signal identity')
            s,h=pair
            require(type(s) is str and type(h) is int and
                    ((s in SYMBOLS and h in (24,72)) or pair==('',0)),'signal value')
        expected=required
        if r['kucoin']!=r['binance']:
            status='disagree'
        elif not s:
            status='blank'
        elif d<=until:
            status='reserved'
        elif d+1+h>=END:
            status='late'
        else:
            expected=required|{'prior_ok'}
            prior=r.get('prior_ok')
            require(type(prior) is tuple and len(prior)==4 and all(type(v) is bool for v in prior),
                    'four typed prior checks required')
            status='admitted' if all(prior) else 'prior_refusal'
            if status=='admitted':
                until=d+1+h
        require(set(r)==expected and type(r['status']) is str and r['status']==status,'inconsistent disposition')


def audited_endpoint(reviews, records, cash, expected):
    """Reconcile economic totals to a separately kept decision log. Use verify_export on saved evidence."""
    derive(reviews)
    require(type(expected) is str and expected==seal(reviews),'unmatched decision receipt')
    with localcontext() as ctx:
        ctx.prec=60
        return BASE['endpoint'](reviews,records,cash)


def verify_export(data,trusted):
    """Requires separately retained receipts from the original synthetic run."""
    require(type(data) is dict and type(trusted) is dict,'receipt format')
    require(data['synthetic'] is True and data['real_authority'] is False and data['fresh_sales']==0,
            'outside scope')
    require(data['at_hour']==END and data['withheld'] is False and not data['causes']
            and not data['unresolved'] and data['outstanding']==0,'incomplete exposure')
    require(type(data['records']) is list and trusted.get('bookings')==seal(data['records']),
            'bookings differ from receipt')
    result=audited_endpoint(data['reviews'], data['records'], data['retained_cash'],trusted.get('decisions'))
    require(data['result']==result,'modified endpoint')
    return True


class Paper(BASE['Paper']):
    def __init__(self,observer):
        super().__init__()
        self.observe=observer
        self.log_copy=[]

    def review(self,d):
        super().review(d)
        frozen=dict(self.log[-1])
        self.log_copy.append(frozen)
        self.observe('review/'+str(d),seal(frozen))

    def result(self,t,errors=()):
        if errors:
            return super().result(t,errors)
        require(not self.open and t==END,'unresolved settlement')
        receipts={'decisions':seal(self.log_copy),'bookings':seal(self.legs)}
        for name,pin in receipts.items():
            self.observe(name,pin)
        checked=audited_endpoint(self.log,self.legs,self.cash,receipts['decisions'])
        evidence=dict(synthetic=True,real_authority=False,fresh_sales=0,withheld=False,
                      at_hour=t,causes=(),reviews=self.log,records=self.legs,unresolved=(),
                      retained_cash=self.cash,outstanding=Decimal(0),result=checked)
        verify_export(evidence,receipts)
        return evidence


def challenge(frames, *, synthetic,observe=None):
    """Consume synthetic batches in chronology. Each hour is observed only after the close."""
    BASE['require_hold']()
    if synthetic is not True:
        raise ValueError('Synthetic fixtures only. All real observations remain blocked.')
    with localcontext() as c:
        c.prec=60
        paper=Paper(observe if observe is not None else lambda name,pin:None)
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
