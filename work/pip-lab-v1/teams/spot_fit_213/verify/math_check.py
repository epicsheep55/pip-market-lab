"""Exact-rational, local-only check of PIP-213 order minima and fees."""
import csv
from dataclasses import dataclass,replace
from fractions import Fraction as F
from pathlib import Path
import sys
from hashlib import sha256
from collections import Counter
import json

assert sys.version_info[:2] == (3,12)
BASE = Path(__file__).resolve().parent
LAB = BASE.parents[2]
SALES=LAB / 'teams/price_room/Sales.csv'
COINS='BNB BTC ETH SOL TAO XRP ZEC'.split()
TOL=F(62,100)*(1-F(999,1000)**2)+F(620,10**6)

@dataclass(frozen=True)
class Market:
    ask:F
    bid:F
    last:F
    tick:F
    step:F
    fee:F
    minvalue:F
    minqty:F
    qstep:F|None=None
    minquote:F=F(0)
    maxquote:F|None=None
    maxqty:F|None=None
    askdepth:F|None=None
    biddepth:F|None=None
    active:bool=True

def down(a,step):
    if a<0 or step<=0:
        raise ValueError('negative or invalid step')
    return (a//step)*step

def permitted(q,minq,maxq):
    return q>=minq and (maxq is None or q<=maxq)

def check(m,cents):
    ticket=F(cents,100)
    assert all(v>0 for v in (m.ask,m.bid,m.last,m.tick,m.step,m.minqty,m.minvalue))
    assert m.ask>=m.bid and 0 < m.fee < 1
    unit=m.ask*(1+m.fee)*m.step
    n=ticket//unit
    q=n*m.step
    assert unit*n<=ticket<unit*(n+1)
    buygross=q*m.ask
    askcost=buygross*(1+m.fee)
    left=ticket-askcost
    funds=down(ticket/(1+m.fee),m.qstep) if m.qstep else None
    q_ok=permitted(q,m.minqty,m.maxqty)
    size_gate=permitted(buygross,m.minquote,m.maxquote) and buygross>=m.minvalue
    fund_gate=(permitted(funds,m.minquote,m.maxquote) and funds>=m.minvalue
               if funds is not None else None)
    marked=down(m.bid*F(17,20),m.tick)
    printed=down(m.last*F(17,20),m.tick)
    assert marked<=m.bid*F(17,20)<marked+m.tick
    assert printed<=m.last*F(17,20)<printed+m.tick
    now=q*m.bid
    stress=q*marked
    lastval=q*m.last
    lastdrop=q*printed
    size_ok=q_ok and size_gate and (lastval>=m.minvalue if m.qstep else True)
    bid_now=now>=m.minvalue
    bid_drop=stress>=m.minvalue
    check_current=(lastval>=m.minvalue if m.qstep else bid_now)
    check_drop=(lastdrop>=m.minvalue if m.qstep else bid_drop)
    buydepth=None if m.askdepth is None else m.askdepth>=q
    selldepth=None if m.biddepth is None else m.biddepth>=q
    if buydepth is None or selldepth is None:
        visible=None
    else:
        visible=buydepth and selldepth
    model=q_ok and m.active and size_ok and check_current and check_drop
    loss=askcost-now*(1-m.fee)
    assert loss==ticket-left-now*(1-m.fee) and loss>=0
    return dict(q=q,buygross=buygross,cost=askcost,left=left,funds=funds,
                q_ok=q_ok,size_gate=size_gate,fund_gate=fund_gate,
                now=now,stress=stress,lastval=lastval,lastdrop=lastdrop,
                lower_bid=marked,lower_last=printed,active=m.active,
                bid_now=bid_now,bid_drop=bid_drop,size_ok=size_ok,
                check_current=check_current,check_drop=check_drop,
                ask_depth=buydepth,bid_depth=selldepth,visible=visible,
                sale=now*(1-m.fee),drop_sale=stress*(1-m.fee),loss=loss,
                model=model,all_values=model and bid_now and bid_drop and fund_gate!=False,
                budget_ok=loss<=TOL,
                spread_cost=q*(m.ask-m.bid),two_fees=(buygross+now)*m.fee)

def calendar(rates):
    if set(rates)!=set(COINS):
        return {'undetermined': sorted(set(COINS)-set(rates))}
    with SALES.open(encoding='utf8',newline='') as f:
        rows=list(csv.DictReader(f))
    periods={}
    for label in ('validation','later'):
        changes=[]
        diff=[]
        by_asset=Counter()
        balance=8_000_000
        minimum=balance
        unfunded=[]
        for r in rows:
            if r['key']!='majors|11|'+label:
                continue
            coin=r['symbol'].removesuffix('USDT')
            fee=rates[coin]
            principal=int(r['principal'])
            assert principal==620000
            ratio=float.fromhex(r['ratio_hex'])
            exact=principal*(1-fee)**2*F(ratio)//1-principal
            model=int(principal*(1-float(fee))**2*ratio)-principal
            if exact!=model:
                diff.append((int(r['entry']),model-exact))
            minimum=min(minimum,balance)
            if 10*principal>balance:
                unfunded.append(r['entry'])
            balance+=model
            changes.append(model)
            by_asset[coin]+=model
        assert len(changes)==124 and sum(changes)==balance-8000000
        periods[label]={'count':len(changes),'net_micro':sum(changes),'best_micro':max(changes),
                        'omit_best_micro':sum(changes)-max(changes),'lowest_entry_cash_micro':minimum,
                        'unfunded':unfunded,'by_asset_micro':dict(by_asset),'binary_differences_micro':diff}
    return periods

def fixtures():
    base=Market(F(1),F(1),F(1),F(1,100),F(1,100),F(1,1000),F(1,2),F(1,100))
    # 0.59 units, 0.5015 at a 15% drop. At 0.59 budget the fee trims to 0.58 units.
    a=check(base,60)
    b=check(base,59)
    assert a['model'] and not b['model'] and b['size_ok'] and not b['check_drop']
    assert a['q']==F('0.59') and b['q']==F('0.58') and a['left']==F('0.00941')
    assert check(replace(base,minvalue=F('0.5015')),60)['model']
    c=check(replace(base,minqty=F(1)),62)
    assert c['size_gate'] and not c['q_ok'] and not c['model']
    d=check(replace(base,qstep=F('0.01'),minqty=F(1)),62)
    assert d['fund_gate'] and not d['model']
    e=check(replace(base,qstep=F('0.01'),last=F('0.94')),62)
    assert e['bid_drop'] and not e['check_drop'] and e['lower_last']==F('0.79')
    assert check(replace(base,biddepth=F('0.01'),askdepth=F(1)),62)['visible']==False
    assert check(replace(base,active=False),62)['model']==False
    assert check(base,62)['budget_ok'] and not check(replace(base,fee=F('0.004')),62)['budget_ok']
    assert down(F('0.718'),F('0.025'))==F('0.7')
    for invalid in [replace(base,ask=F(0)),replace(base,fee=F(0)),replace(base,step=F(0))]:
        try:
            check(invalid,62)
        except AssertionError:
            continue
        raise AssertionError('invalid inputs passed')
    assert calendar({})=={'undetermined':COINS}
    return ['entry_only','equal_threshold','base_min','quote_independent','positive_remainder',
            'last_vs_bid','depth','disabled','cost_ceiling','non-power-of-ten','invalid','missing_rates']

if __name__=='__main__':
    print(fixtures())
