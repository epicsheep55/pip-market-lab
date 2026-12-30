"""Reproducible synthetic stress checks. No archive required."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import *
from rebuild import invented, section, label, LABELS, MONTHS
from random import Random
from gains import tests

def calendar_tests():
    title="invented table"
    table=[title,","+",".join(label(t) for t in LABELS)] + [f"{m}"+",0"*32 for m in MONTHS]
    assert len(section(table,title))==len(MONTHS)
    assert all(r.count(None)==32 for r in section(table,title,True))
    def fails(bad):
        try:
            section(bad,title)
        except AssertionError:
            return
        raise AssertionError("accepted invalid calendar or reorder")
    fails(table[:-1])
    fails(table[:33]+table[34:])
    fails(table[:453]+table[452:])
    fails([title,table[1].replace("ME2 BM1 OP2","ME1 BM1 OP2")]+table[2:])
    hidden=[None]*180
    raw=dict(months=[y*100+m for y in range(2000,2015) for m in range(1,13)],returns=hidden,labels=LABELS)
    cases,_,_=study(raw)
    assert len(cases)==20
    assert all(v["n"]==0 and v["skipped"]==1 and v["median_paid"] is None for v in cases.values())
    return 7

def bounds_tests():
    rng=Random(304)
    n=0
    for length in (1,12,60,120):
        for _ in range(100):
            saved=D(rng.randint(35000,1500000))
            factors=[D(rng.randint(8000,12500))/10000 for _ in range(length)]
            actual=trial(saved,factors)
            for k,limit in enumerate(ceiling(saved,factors)):
                retain=k==0
                assert (limit>=TARGET)==(actual.both if retain else actual.guarded)
                if limit>=ZERO:
                    assert straight(saved,factors,max(ZERO,limit-CENT),retain)
                    assert not straight(saved,factors,limit+CENT,retain)
                else:
                    assert not straight(saved,factors,ZERO,retain)
                n+=1
    return n
if __name__=="__main__":
    assert __debug__ and sys.version_info[:2]==(3,12)
    invented()
    tests()
    print("Synthetic calendar checks",calendar_tests(),"ceiling checks",bounds_tests())
