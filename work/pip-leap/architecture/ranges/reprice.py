"""Independent per-leg rational reconstruction by monotonic search on the price grid."""
from fractions import Fraction
from math import ceil,floor
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
if not (ROOT/'interior.py').is_file():sys.path.insert(0,str(ROOT.parent/'depth'))
from interior import root
SCALE=2**64
def check(ok,why):
    if not ok:raise ValueError(why)

def trade(x,y,depth,down):
    # Integral of constant liquidity for the absolute moves in root and reciprocal root.
    d1=Fraction(abs(x-y)*depth,SCALE)
    d0=Fraction(abs(x-y)*depth*SCALE,x*y)
    return (d0,d1)if down else (d1,d0)

def oracle(pool,row,book):
    x=pool['sqrt']
    depth=pool['liquidity']
    remaining=row['gross']
    down=row['src']==pool['t0']
    fee=Fraction(pool['fee'],1000000)
    layers=book['levels'] if row['method']=='extended' else []
    candidates=sorted([i for i in layers if (root(i['tick'])<x)==down],
                       key=lambda a:a['tick'],reverse=down)
    if row['method']=='baseline':
        todo=[dict(end=pool['lower'if down else 'upper'])]
    else:
        todo=[a|dict(end=root(a['tick']))for a in candidates]
    calculated=0
    logs=[]
    for layer in todo:
        if not remaining:break
        check(not layer.get('orders'),'orders')
        limit=layer['end']
        # Search for the largest move whose exact input fits after fees.
        low,high=0,abs(limit-x)+1
        sign=-1 if down else 1
        cap=floor(remaining*(1-fee))
        while low+1<high:
            m=(low+high)//2
            need,_=trade(x,x+sign*m,depth,down)
            if need<=cap:low=m
            else:high=m
        y=x+sign*low
        debited,returned=trade(x,y,depth,down)
        debit,out=ceil(debited),floor(returned)
        full=y==limit
        check(low>0 and out>0 and 0<debit<=cap,'zero or invalid step')
        check(not full or row['method']=='extended','boundary')
        charge=ceil(debit/(1-fee))-debit if full else remaining-debit
        remaining-=debit+charge
        calculated+=out
        after=depth+sign*layer['net'] if full else depth
        check(after>0 and (remaining>0)==full,'no next interval')
        if row['method']=='extended':
            hypothetical=depth+sign*layer['net']
            check(0<=hypothetical<2**128,'hypothetical depth')
            exiting=Fraction(layer['gross']-sign*layer['net'],2)
            check(exiting.denominator==1 and 0<=exiting<=depth,'source liquidity at tick')
            check(0<=layer['gross']-exiting<=hypothetical,'new liquidity at tick')
        logs.append(dict(target=layer.get('tick'),price0=x,price1=y,before=depth,after=after,
                         reached=full,amount=debit,fee=charge,out=out,left=remaining))
        x,depth=y,after
    check(remaining==0 and logs,'incomplete')
    check(row['dst']==pool['t1'if down else 't0'] and
        row['src']==pool['t0'if down else 't1'],'token')
    check(0<calculated<=pool['usable1'if down else 'usable0'],'balance')
    check((row['received'],row['sqrt_end'])==(calculated,x),'output mismatch')
    check(row['crossed']==len(logs)-1<=8,'crossings')
    check(sum(k['amount']for k in logs)==row['curve_input'] and
          sum(k['fee']for k in logs)==row['unspent_or_fee'],'fee or net')
    if row['method']=='extended':
        check(logs==row['detail'] and row['net']==row['curve_input'],'log')
        i=row['new_tick']
        check(root(i)<=x<root(i+1),'terminal tick')
        check(pool['tick']//pool['spacing']!=i//pool['spacing'],'unchanged interval')
    else:
        check(row['method']=='baseline'and row['net']==cap and pool['lower']<x<pool['upper'],'interior')
    return len(logs)

def certify(pools,books,steps):
    """Reprice each computed leg, including a prefix if a later leg was unavailable."""
    total=0
    for leg in steps:
        k=leg['pool']
        total+=oracle(pools[k],leg,books.get(k))
    return total
