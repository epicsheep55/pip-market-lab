"""Exact reconciliation of admitted synthetic legs only. No price source or simulator."""
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
RULE_PIN = '92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e'
RULE_FILE = HERE.parents[3]/'teams/quantity_hold/Rules.json'
FEEDS = ('kucoin','binance')
ARMS = {(venue,m) for venue in FEEDS for m in (0,200)}
AMOUNTS = ('units','buy','sell','debit','credit','net')
FIELDS = set(AMOUNTS) | set('d symbol hours feed micro status cap entry exit reason'.split())


def require(value,message):
    if not value:
        raise ValueError(message)


def exact(value):
    require(type(value) is Decimal and value.is_finite(),'finite Decimal required')
    return F(value)


def arm(key):
    require(type(key) is tuple and len(key)==2 and type(key[0]) is str and
            type(key[1]) is int and key in ARMS,'invalid arm')
    return key


def books(records,balances):
    """Return True for reconciled books, including complete but unprofitable trials.

    The caller supplies the admission calendar and verifies all opening refusals.
    The endpoint separately checks the trial criterion. Only booked transaction
    amounts, authorized static lot metadata and the supplied balances enter here.
    """
    raw=RULE_FILE.read_bytes()
    require(sha256(raw).hexdigest()==RULE_PIN,'static specifications changed')
    rules={s:{k:F(x) for k,x in spec.items()} for s,spec in json.loads(raw).items()}
    endings={arm(k):exact(v) for k,v in balances.items()}
    require(endings.keys()==ARMS,'terminal balance coverage')
    by_time={}
    for row in records:
        require(isinstance(row,dict) and row.keys()==FIELDS,'record shape')
        k=arm((row['feed'],row['micro']))
        d,h,s=row['d'],row['hours'],row['symbol']
        require(type(d) is int and 0<=d<8736 and d%6==0,'decision')
        require(type(s) is str and s in rules and type(h) is int and
                h in (24,72) and d+1+h<8736,'scheduled hold')
        legs=by_time.setdefault(d,{})
        require(k not in legs,'duplicate booking')
        legs[k]=row
    cash=dict.fromkeys(ARMS,F(8))
    through=-1
    for d,legs in sorted(by_time.items()):
        require(legs.keys()==ARMS and len({(r['symbol'],r['hours']) for r in legs.values()})==1,
                'paired leg identity')
        require(d>through,'reservation overlap')
        through=d+1+next(iter(legs.values()))['hours']
        for k,r in legs.items():
            require(type(r['entry']) is int and r['entry']==d+1,'entry')
            cap=exact(r['cap'])
            require(cap==min(F(62,100),cash[k]/10),'cap from wrong balance')
            q,buy,sell,debit,credit,net=map(exact,(r[field] for field in AMOUNTS))
            require(type(r['status']) is str and type(r['reason']) is str,'status or reason')
            if r['status']=='open_refusal':
                require(r['reason']=='open' and r['exit'] is None and
                        not any((q,buy,sell,debit,credit,net)),'refusal must leave no lot')
                continue
            require(r['status']=='sold' and type(r['exit']) is int,'missing settlement')
            if r['reason']=='stop':
                require(d+1<=r['exit']<through and sell<=buy*F(85,100)*F(999,1000),'stop')
            else:
                require(r['reason']=='time' and r['exit']==through,'expiry')
            spec=rules[r['symbol']]
            require(spec['minimum']<=q<=spec['maximum'] and q%spec['step']==0,'lot')
            for price in (buy,sell):
                require(price>0 and price%spec['tick']==0,'booked tick')
                require(max(spec['quote_min'],spec['min_funds'])<=price*q<=spec['quote_max'],
                        'booked notional')
            fee=F(k[1],10**6)
            principal=q*buy
            require(principal>=F(42,100) and debit==principal*F(1001,1000)+fee,'purchase debit')
            require(0<debit<=cap<=cash[k] and
                    debit+buy*spec['step']*F(1001,1000)>cap,'affordable quantity')
            require(credit==q*sell*F(999,1000)-fee and credit>0,'sale credit')
            require(net==credit-debit,'net mismatch')
            # Between consecutive admissions every sale must finish by its planned hour.
            cash[k]-=debit
            require(cash[k]>=0,'overdraft')
            cash[k]+=credit
    require(cash==endings,'separate terminal balances')
    return True
