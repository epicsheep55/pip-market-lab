"""Independent pre-score controls for PIP-146. No original price tape is opened."""
from fractions import Fraction
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import replay as r


class Synthetic:
    def __init__(self,h,series,missing=None):
        self.h=h
        self.series=series
        self.missing=missing

    def historical(self,symbol,decision,n):
        assert symbol=='TEST' and n==7*self.h+1 and decision==0
        bars=[]
        for t in range(-n,0):
            value=self.series[(t+n)//self.h] if (t+n)%self.h==0 else 1
            bars.append((value,value,value,value,0 if t==self.missing else 10,4,2))
        return bars


def tests():
    assert r.checksum(HERE.parent/'Plan.md')==r.SPEC
    checks={}
    for h in (12,24,48,96):
        def decision(v,size=r.P,missing=None):
            return r.classify(Synthetic(h,v,missing),h,0,'TEST',size)
        down=[100,97,94,91,88,85,82,79]
        assert decision(down)=='retained'
        assert decision(down,610000)=='undersized'
        for t in (-7*h-1,-2,-1):
            assert decision(down,missing=t)=='unavailable'
        assert decision([100,97,94,91,88,88,88,88])=='retained'
        assert decision([100,97,94,91,91,91,91,91])=='below'
    checks['falling_only']='retained'
    checks['interior_gap']='unavailable'
    # Exact payoff boundary and the immediately preceding zero-gain interval.
    zero=626200*1000**2
    first=626201*1000**2
    start=r.P*998**2
    assert not r.supports(start,zero)
    assert not r.supports(start,first-1)
    assert r.supports(start,first)
    checks['first_positive']='gross 626201, lower floor rejected'
    # Matched cells preserve the original same-month, same-name mix. An apparently
    # favorable aggregate comparison has negative within-cell performance here.
    def item(symbol,net,retain):
        return ([r.when('2026-02'),symbol,None,None,None,None,None,net],retain)
    rows=[item('A',4,True),item('A',8,False),item('B',-50,False),item('B',-50,False)]
    expected,flat,base,n=r.grouping(rows)
    assert (expected,flat,base,n['mixed'])==(6,-22,-88,1)
    checks['random_reversal']=dict(retained=4,unstratified=-22,matched=6)
    no_test=[item('A',4,True),item('B',-50,False)]
    matched,_,_,n=r.grouping(no_test)
    assert matched==4 and n['mixed']==0
    fractional=[item('A',1,True),item('A',0,False),item('A',0,False)]
    assert r.grouping(fractional)[0]==Fraction(1,3)
    # Lookback indexing clips before the decision itself, irrespective of its value.
    unit=r.BAR.pack(1,1,1,1,1,1,1)
    for now in (0,1,1000000):
        end=r.BAR.pack(*([now]*7))
        info=dict(start=0,hours=91,end=91*r.HOUR,bar='open high low close quote count takerQuote',
                  symbols=['TEST','B','C','D','E','F','G'])
        g=r.Grid(info,(unit*90+end)*7)
        assert r.classify(g,12,90*r.HOUR,'TEST',620000)=='below'
        assert r.classify(g,12,84*r.HOUR,'TEST',620000)=='unavailable'
    checks['future_mutation']='unchanged'
    assert r.fits(6262000,r.P,3100) and not r.fits(6261999,r.P,3100)
    assert r.fits(6324000,r.P,6200) and not r.fits(6323999,r.P,6200)
    checks['affordability']='one unit below fails'
    return checks


if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
    assert sys.flags.no_site and sys.flags.isolated
    print('synthetic',r.write_once('Synthetic.json',tests()))
    print('code',r.write_once('Seal.json',{name:r.checksum(HERE/name) for name in
          ('Before.md','replay.py','synthetic.py','Synthetic.json')}))
