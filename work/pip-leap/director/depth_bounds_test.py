"""Standalone, deterministic synthetic checks for depth_bounds. No file inputs."""
from depth_bounds import *
from dataclasses import replace
from random import Random


def reference(leg,gross):
    # Synthetic direct-price check of the inverse algorithm only.
    z = gross*(DEN-leg.fee)//DEN
    l,p = leg.L,leg.p
    if leg.zero_in:
        s = up(l*Q*p,l*Q+z*p)
        y = l*(p-s)//Q
    else:
        s = p+z*Q//l
        y = l*Q*(s-p)//(s*p)
    return y if leg.lo<s<leg.hi and 0<y<=leg.usable else None


def case(legs,amount):
    y = amount
    for leg in legs:
        y = reference(leg,y)
        if y is None:
            break
    try:
        result = value(legs,amount)[0]
    except Unsupported:
        result = None
    assert y==result,(legs,amount,y,result)
    return y


def check_bounds():
    rng = Random(648123)
    n = 0
    distinct = set()
    for i in range(160):
        legs = []
        for j in range(1+i%4):
            p = rng.randint(Q//2,2*Q)
            L = rng.choice([10**5,10**8,10**11,10**14,2**65+31])
            fee = rng.choice([0,1,1999,2000,3500,999999])
            usable = rng.choice([1,10**5,10**8,2**60])
            legs.append(Interior(p,L,fee,p*9//10,p*11//10,usable,bool((i+j)%2)))
        for goal in (1,P,823064):
            pred = chain_interval(legs,goal)
            probes = {1,2,100_000,P,823064}
            if pred is not None:
                lo,hi = pred
                probes.update((max(1,lo-1),lo,lo+1,max(1,hi-1),hi,hi+1))
            for amount in sorted(probes):
                y = case(legs,amount)
                valid = y is not None and y>=goal
                assert valid == (pred is not None and pred[0]<=amount<=pred[1])
                distinct.add((len(legs),valid))
                n += 1
    assert len(distinct)==8,distinct
    return n


def check_pair():
    rec = dict(ok=True,t0='JUP',d0=6,t1='USDC',d1=6,fee=0,
               sqrt=18446762520453625325,liquidity=10**14,
               lower=Q,upper=Q+Q//1000,usable0=10**14,usable1=10**14)
    pools = {'JUP-USDC':rec,'WSOL-USDC':dict(rec,t0='WSOL',d0=9),
             'JUP-WSOL':dict(rec,t1='WSOL',d1=9)}
    a = dict(slot='1a',clock=10000,bank=2,pools=pools)
    b = dict(slot='1b',clock=11020,bank=3,pools=pools)
    y = pair(a,b,'JUP',False)
    assert (y['buy'],y['same'],y['later']) == (723660,723661,723661)
    assert y['same_ceiling']==P-1
    n = 2
    for via in (False,True):
        baseline = pair(a,b,'JUP',via)
        assert 0<baseline['same']==baseline['later']<P
        assert not baseline['same_coverage']['no_deposit']['covered']
        n += 2
        for seconds in (899,900,1140,1141):
            later = pair(a,dict(b,clock=a['clock']+seconds),'JUP',via)
            assert bool(later['later']) == (900<=seconds<=1140)
            n += 1
        for replacement in (dict(clock=None),dict(slot='2b'),dict(bank=2),dict(bank=True),dict(pools={})):
            later = pair(a,dict(b,**replacement),'JUP',via)
            assert later['later'] is None and later['same']==baseline['same']
            n += 1
        key = 'WSOL-USDC' if via else 'JUP-USDC'
        for limit in (baseline['same']-1,baseline['same']):
            mod = {**pools,key:dict(pools[key],usable1=limit)}
            changed = pair(dict(a,pools=mod),b,'JUP',via)
            assert bool(changed['same']) == (limit==baseline['same'])
            assert changed['later']==baseline['later']
            n += 2
        low = rec['lower']
        top = rec['upper']
        for change in (dict(sqrt=low+up(low,10**8)),dict(sqrt=top-up(top,10**8)),
                       dict(ok=False),dict(t0='RAY'),dict(fee=True),dict(d1=9),
                       dict(usable1=0),dict(liquidity=0)):
            mod = {**pools,key:dict(pools[key],**change)}
            assert pair(dict(a,pools=mod),b,'JUP',via)['buy'] is None
            n += 1
    return n


def check_cash():
    assert hurdle(0)['whole']==729791 and hurdle(0)['positive']==729792
    assert hurdle(LOCK)['whole']==823064 and hurdle(LOCK)['positive']==823064
    assert hurdle(LOCK)['entry']==F('819999.15425')
    assert hurdle(LOCK)['required']==F('823063.65425')
    assert hurdle(1_521_838)['fits'] and not hurdle(1_521_839)['fits']
    assert hurdle(None) is None
    a = Interior(Q,10**11,2000,Q*9//10,Q*11//10,10**9,False)
    b = replace(a,p=Q*11//10,hi=Q*12//10,zero_in=True)
    assert recovery([a,b],823064)['covered']
    assert not recovery([a,replace(b,p=Q*104//100)],823064)['covered']
    assert recovery([a,replace(b,p=Q*104//100)],729791)['covered']
    return 9


if __name__=='__main__':
    print(dict(bounds=check_bounds(),pair=check_pair(),cash=check_cash(),observations=0))
