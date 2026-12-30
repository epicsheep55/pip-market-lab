"""Invented arithmetic witnesses only. No pool identities, sources or network."""
from fractions import Fraction as Q
from collections import Counter


def ambiguity():
    # Scaled pedagogical square-root coordinates, no asserted venue grid.
    initial = Q(1)
    edge = Q(2)
    observed_liquidity = 1200
    total = 1800
    before = observed_liquidity*(edge-initial)
    left = total-before
    partial = observed_liquidity*(1/initial-1/edge)
    assert before==1200 and left==600 and partial==600
    outcomes={}
    for delta in (0,1200,-1200):
        other = observed_liquidity+delta
        if other<=0:
            outcomes[delta]=None
            continue
        final = edge+left/other
        assert edge<final<3
        after = other*(1/edge-1/final)
        outcomes[delta] = int(partial)+int(after)
    assert outcomes=={0:720,1200:733,-1200:None}
    return outcomes


def checks():
    # Extra artificial step boundaries can change net input.
    keep=lambda amount: 999500*amount//1000000
    assert keep(2)==1 and keep(1)+keep(1)==0
    # Signed array indexing on a toy span of 60 ticks.
    assert [t//60*60 for t in (-61,-60,-59,-1,0,59,60)]==[-120,-60,-60,-60,0,0,60]
    # A missing neighborhood must not become a gain.
    base = ["priced"]*6+["outside"]*4
    candidate = ["priced"]*6+["outside"]+["unknown"]*3
    pairs = Counter(zip(base,candidate,strict=True))
    assert pairs["outside","priced"]==0
    assert pairs["outside","unknown"]==3
    # Equal totals can conceal displaced coverage.
    candidate = ["priced"]*5+["unknown","priced"]+["outside"]*3
    pairs = Counter(zip(base,candidate,strict=True))
    assert pairs["outside","priced"]==pairs["priced","unknown"]==1
    assert base.count("priced")==candidate.count("priced")
    return "fee rounding, signed indexing and two support transitions passed"


if __name__=="__main__":
    print(ambiguity())
    print(checks())
