"""Necessary reverse-minimum interval. Arithmetic only, no recorded quote inferred."""
from decimal import Decimal as D
from fractions import Fraction as F
from math import ceil
from pathlib import Path
import runpy

CORE=runpy.run_path(str(Path(__file__).with_name('compare.py')))
compare=CORE['compare']


def interval(rate,mode,low,high):
    compare(1,rate,mode,low,high)  # validate normalized inputs
    r=F(rate)
    minimum=F(19,20)*F(1,2)*max(r,1)
    fixed=F(CORE['COST']['FIXED'][mode])
    cap=F(ceil(F(high)/2),10_000)  # 50,000 lamports rounded up by $0.0001
    def required(leg):
        return ceil((minimum+2*leg)*1_000_000/min(r,1))
    lower=required(cap)
    last=required(fixed)-1
    return dict(cap_threshold=lower,fixed_threshold=last+1,
                linked_atoms=[lower,last] if lower<=last else None)


def prove():
    examples=[]
    count=0
    for m in ('fixed_2c','fixed_3c'):
        for r in map(D,('0.995','0.999999','1','1.000001','1.005')):
            for lower,upper in (('100','102'),('398','398'),('398','398.0001'),
                                ('398','400'),('598','598'),('598','598.0001')):
                low,high=D(lower),D(upper)
                expected=interval(r,m,low,high)
                a,b=expected['cap_threshold'],expected['fixed_threshold']
                for atoms in {a-1,a,a+1,b-1,b,b+1}:
                    tests=compare(atoms,r,m,low,high)
                    assert (tests['dear']>=0)==(atoms>=a)
                    assert (tests['fixed']>=0)==(atoms>=b)
                    assert (tests['outcome']=='robust_difference')==(a<=atoms<b)
                    count+=1
                if r==1 and (lower=='100' or (upper=='400' and m=='fixed_2c')):
                    examples.append(dict(rate='1',mode=m,low=lower,high=upper,**expected))
    return dict(synthetic=True,confirmed_threshold_checks=count,examples=examples)
