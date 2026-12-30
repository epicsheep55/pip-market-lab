"""Read-only check of the prospective eight-start affordability diagnostic.
No data retrieval. Callers supply independently authorized normalized packets.
Only coverage is returned until all sixteen observations are released.
"""
from depth_bounds import P,CAP,Q,Interior,chain,chain_interval,Unsupported,need,positive
from depth_contract import bind,scheduled,LABELS,TOKENS
from fractions import Fraction as F
from collections import Counter
from math import floor
from pathlib import Path
from hashlib import sha256
from itertools import product
import json

MINIMUM=420000
FEE=50000
DEPOSITS=(0,767350,1521825)
FIXED=F(6129,100000)  # micro-USDC per lamport
METHOD='a5e24830bfdb5d4d80e7b658f7a21b6e6b405a4dae15b7a47ea2cb2460c6c014'
LOCK='62df45bc831301b345de7f8fc7d5391eed88d472208875ad25c18f1d211c37b9'


def spot(frame):
    """Return micro-USDC per lamport as a Fraction. Guard price only."""
    if frame is None:return None
    try:
        need(positive(frame.get('bank')) and positive(frame.get('clock')),'no bank')
        curve=Interior.from_pool(frame['pools']['WSOL-USDC'],'WSOL','USDC')
        m=F(curve.p**2,Q**2)
        if not curve.zero_in:m=1/m
        x,y=curve.reserves()
        assert m==y/x and m>0
        return m
    except Unsupported:return None


def opening(m,deposit):
    need(type(deposit)is int and deposit in DEPOSITS,'unsupported hypothesis')
    used=deposit+FEE
    ceiling=F(CAP-P,used)
    minimum_ceiling=F(CAP-MINIMUM,used)
    res=dict(locked_lamports=deposit,original_cutoff_usd=ceiling*1000,
             minimum_cutoff_usd=minimum_ceiling*1000)
    if m is None:return dict(res,original_fits=None,stake=None,status='unpriced SOL')
    need(type(m)is F and m>0,'exact SOL mark')
    max_size=floor(CAP-used*m)
    assert max_size+used*m<=CAP<max_size+1+used*m
    candidate=min(P,max_size)if max_size>=MINIMUM else None
    fit=P<=max_size
    assert fit==(P+used*m<=CAP)==(m<=ceiling)
    assert (candidate is not None)==(m<=minimum_ceiling)
    status='below minimum' if candidate is None else 'unchanged' if fit else 'reduced'
    return dict(res,spot_usd=m*1000,original_fits=fit,stake=candidate,
                status=status,locked_micro=deposit*m,first_fee=FEE*m,
                maximum=max_size,room_minus_original=max_size-P,
                original_entry=P+used*m,adjusted_entry=None if candidate is None else candidate+used*m)


def cost_basis(p,entry,exit_price,deposit):
    need(positive(p)and MINIMUM<=p<=P,'principal')
    need(type(entry)is F and type(exit_price)is F and min(entry,exit_price)>0,'fee marks')
    need(type(deposit)is int and deposit in DEPOSITS,'deposit')
    charge=p+entry*(deposit+FEE)+FEE*exit_price
    return dict(total=charge,opening_fee=entry*FEE,closing_fee=FEE*exit_price,
                retained_deposit=entry*deposit,strict_gain=floor(charge)+1)


def route(start,end,coin,via,amount):
    """Bind every output atom to the same path and cap-independent purchase size."""
    need(positive(amount)and MINIMUM<=amount<=P,'invalid ticket')
    rec=dict(amount=amount,lot=None,sale=None)
    if start is None:return dict(rec,state='pending purchase')
    if not positive(start['bank']):return dict(rec,state='no bank at purchase')
    try:
        buy=chain(start['pools'],coin,via)
        lot=amount
        for leg in buy:
            lot=leg.exact(lot)
        rec['lot']=lot
    except Unsupported:return dict(rec,state='unsupported purchase')
    if end is None:return dict(rec,state='pending sale')
    if (end['slot']!=start['slot'][0]+'b' or not positive(end['bank'])
        or end['bank']<=start['bank'] or not 900<=end['clock']-start['clock']<=1140):
        return dict(rec,state='unsupported interval')
    try:
        sell=chain(end['pools'],coin,via,True)
        y=lot
        for leg in sell:
            y=leg.exact(y)
        admissible=chain_interval(buy+sell,y)
        beyond=chain_interval(buy+sell,y+1)
        assert admissible and admissible[0]<=amount<=admissible[1]
        assert not beyond or not beyond[0]<=amount<=beyond[1]
        return dict(rec,state='priced',sale=y)
    except Unsupported:return dict(rec,state='unsupported sale')


def result_for(ticket,prices,mi,mo,deposit):
    size=ticket['stake']
    if size is None:return dict(state=ticket['status'])
    if prices['sale']is None:return dict(state=prices['state'])
    if mo is None:return dict(state='missing final SOL mark')
    assert size==prices['amount'] and mi is not None
    expense=cost_basis(size,mi,mo,deposit)
    net=prices['sale']-expense['total']
    assert (net>0)==(prices['sale']>=expense['strict_gain'])
    return dict(state='measured',expenses=expense,net=net,
                sign='positive'if net>0 else 'negative'if net<0 else 'zero')


def one_start(i,frames):
    a=frames.get(f'{i}a')
    b=frames.get(f'{i}b')
    mi,mo=spot(a),spot(b)
    openings=[opening(mi,d)for d in DEPOSITS]
    out=[]
    for coin,via in product(TOKENS,(False,True)):
        orig=route(a,b,coin,via,P)
        cache={P:orig}
        for ticket in openings:
            dep=ticket['locked_lamports']
            amt=ticket['stake']
            if amt is not None and amt not in cache:
                cache[amt]=route(a,b,coin,via,amt)
            adjusted=cache.get(amt)
            if adjusted:
                for key in ('lot','sale'):
                    if adjusted[key]is not None and orig[key]is not None:
                        assert adjusted[key]<=orig[key]
            change=result_for(ticket,adjusted,mi,mo,dep)
            out.append(dict(start=i,coin=coin,via=via,deposit=dep,ticket=ticket,
                            original=orig,resized=adjusted,result=change))
    assert len(out)==18
    return out


def count_cases(cases):
    status=Counter(x['ticket']['status']for x in cases)
    outcomes=Counter(x['result'].get('sign',x['result']['state'])for x in cases)
    return dict(planned=len(cases),ticket_status=status,
                confirmed_entry=sum(x['ticket']['stake']is not None for x in cases),
                priced_purchase=sum(bool(x['resized'] and x['resized']['lot'])for x in cases),
                priced_round_trip=sum(bool(x['resized'] and x['resized']['sale'])for x in cases),
                net_complete=sum(x['result']['state']=='measured' for x in cases),
                outcomes=outcomes)


def check(packets):
    frames,digests=bind(packets)
    need(set(frames)==set(LABELS[2:2+len(frames)]),'expected released 2a onward, no gaps')
    for k,frame in frames.items():
        if frame['clock'] is not None:
            need(-60<=frame['clock']-scheduled(k)<92,'ambiguous receipt boundary')
    coverage=dict(released=len(frames),planned=16,marks=sum(spot(v)is not None for v in frames.values()),
                  released_openings=sum(k.endswith('a')for k in frames),
                  released_pairs=sum(k.endswith('b')for k in frames))
    out=dict(method_sha=METHOD,plan_seal=LOCK,inputs=digests,coverage=coverage,complete=len(frames)==16)
    if len(frames)!=16:
        # No price, category decision or stake values leave this branch.
        counts={}
        eligible=[x for i in range(2,10) if f'{i}a'in frames for x in one_start(i,frames)]
        for dep in DEPOSITS:
            rows=[x for x in eligible if x['deposit']==dep]
            c=count_cases(rows)
            counts[dep]={key:c[key]for key in ('planned','priced_purchase','priced_round_trip','net_complete')}
        out['partial_coverage']=counts
        return out
    cases=[x for i in range(2,10)for x in one_start(i,frames)]
    assert len(cases)==144
    full={}
    for deposit in DEPOSITS:
        group=[x for x in cases if x['deposit']==deposit]
        assert len(group)==48
        by_route={coin+('-via'if via else '-direct'):count_cases(
            [x for x in group if x['coin']==coin and x['via']==via])
            for coin,via in product(TOKENS,(False,True))}
        by_start={i:count_cases([x for x in group if x['start']==i])for i in range(2,10)}
        full[deposit]=dict(overall=count_cases(group),by_start=by_start,by_route=by_route,
                           fixed=opening(FIXED,deposit))
    out.update(hypotheses=full,cases=cases)
    return out


def encode(x):
    if type(x)is F:return [x.numerator,x.denominator]
    raise TypeError(type(x))


def publish(packets):
    here=Path(__file__).resolve().parent
    raw=(here.parent/'architecture'/'affordability'/'Test.md').read_bytes()
    need(sha256(raw).hexdigest()==METHOD,'method changed')
    full=check(packets)
    need(full['complete'],'cannot publish a partial comparison')
    b=(json.dumps(full,default=encode,indent=2)+'\n').encode()
    dest=here/'affordability-check-09.json'
    if dest.exists():need(dest.read_bytes()==b,'prior output')
    else:
        with dest.open('xb')as f:f.write(b)
    return sha256(b).hexdigest()
