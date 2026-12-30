"""Exact independent comparison of synthetic USD margins. No market or decision interface."""
from collections import Counter
from decimal import Decimal as D
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
import runpy

BASE=Path(__file__).resolve().parent
SOURCE='7946bd386be32475ef51f1f46f261f5cdbe98898e277a3c22582432998a9ad8a'


def audit(compare):
    """Compare integer-atom neighbors at every sign boundary against exact rational values."""
    src=BASE/'witnesses.py'
    assert sha256(src.read_bytes()).hexdigest()==SOURCE
    amounts=runpy.run_path(str(src))['amounts']
    labels=Counter()
    cases=set()
    modes=('fixed_2c','fixed_3c')
    for mode in modes:
        for rate in map(D,('0.995','0.999999','1','1.000001','1.005')):
            for l,h in [('100','102'),('59','60'),('60','60.0001'),('400','600'),('401','601')]:
                low,high=D(l),D(h)
                margins=amounts(0,mode,rate,low,high)
                neighbors={484999,485000,485001,485199,485200,490000,
                           514999,515000,515001,534999,535000,535001}
                for margin in margins:
                    pivot=(-margin)//min(Q(1),Q(rate))
                    neighbors.update((pivot-1,pivot,pivot+1))
                for returned in sorted(neighbors):
                    a,b,c=amounts(returned,mode,rate,low,high)
                    assert b>=c
                    outcome=('fixed_nonnegative' if a>=0 else 'both_caps_short' if b<0
                             else 'robust_difference' if c>=0 else 'mixed')
                    params=returned,rate,mode,low,high
                    got=compare(*params)
                    assert type(got) is dict and set(got)=={'fixed','cheap','dear','outcome'},('fields',params)
                    for name,value in zip(('fixed','cheap','dear'),(a,b,c),strict=True):
                        actual=got[name]
                        assert type(actual) is D and actual.is_finite(),('amount type',params,name)
                        assert Q(actual)*10**6==value,('exact margin',params,name,actual,str(value))
                    assert got['outcome']==outcome,('outcome',params,outcome,got['outcome'])
                    labels[outcome]+=1
                    cases.add(params)
    assert labels.keys()=={'fixed_nonnegative','both_caps_short','robust_difference','mixed'}
    assert len(cases)==sum(labels.values())
    return dict(cases=len(cases),margins=3*len(cases),outcomes=dict(sorted(labels.items())),
                synthetic=True,mode_count=2,rate_count=5,interval_count=5)
