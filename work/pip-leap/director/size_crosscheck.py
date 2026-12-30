"""Cross-check competing proofs on fictitious proof cases only."""
from affordability_test import sample
from size_exclusion import classify,DEPOSITS,TOKENS,Q,PUBLIC_STATUS,MINIMUM,P,chain,chain_interval,intersect,spot,opening
from collections import Counter
from itertools import product
from pathlib import Path
from copy import deepcopy
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'engineering'))
from integer_existence import synthetic_case

def fixtures():
    a,b=sample('2a'),sample('2b',True)
    yield a,b
    for slot,name in product(('a','b'),a['pools']):
        x,y=deepcopy(a),deepcopy(b)
        (x if slot=='a'else y)['pools'][name]=dict(ok=False,why='invented unavailable')
        yield x,y
    for fail in ['time','bank','empty','full','trim','missing']:
        x,y=deepcopy(a),deepcopy(b)
        if fail=='time':y['clock']=x['clock']+899
        if fail=='bank':y['bank']=x['bank']
        if fail=='empty':x['pools']['JUP-USDC']['usable0']=1
        if fail=='full':y['pools']['JUP-USDC']['usable1']=1
        if fail=='trim':x['pools']['JUP-USDC']['usable0']=500000
        if fail=='missing':y=None
        yield x,y
    for resize,clip in product((False,True),(False,True)):
        x,y=deepcopy(a),deepcopy(b)
        y['pools']['JUP-USDC'].update(sqrt=Q*11//10,lower=Q,upper=Q*12//10)
        if resize:x['pools']['WSOL-USDC'].update(sqrt=Q,lower=Q//2,upper=2*Q)
        if clip:x['pools']['JUP-USDC']['usable0']=500000
        yield x,y

def run():
    seen=Counter()
    for a,b in fixtures():
        for coin,via,d in product(TOKENS,(False,True),DEPOSITS):
            ours=classify(a,b,coin,via,d)
            theirs=synthetic_case(a,b,coin+('-via'if via else '-direct'),d)
            if ours=='missing_start_mark':status='UNKNOWN_DOMAIN'
            elif ours=='budget_below_minimum':status='EMPTY_DOMAIN'
            elif ours in ('no_supported_entry','no_supported_reversal'):status='NO_SUPPORTED_SIZE'
            elif ours.startswith(('excluded','positive')):
                status='FULL'if ours.endswith('_full')else 'PARTIAL'
                legs=chain(a['pools'],coin,via)+chain(b['pools'],coin,via,True)
                allowed=(MINIMUM,opening(spot(a),d)['stake'])
                span=intersect(allowed,chain_interval(legs))
                assert span and span[1]-span[0]+1==theirs['supported']
                assert theirs['exists']==ours.startswith('positive')
            else:
                status='UNKNOWN'
                assert theirs['exists']is None
            assert theirs['status']==status,(ours,theirs,coin,via,d)
            seen[ours]+=1
    assert set(seen)==set(PUBLIC_STATUS)
    assert sum(seen.values())==450
    print('Independent synthetic agreements',sum(seen.values()),dict(seen))

if __name__=='__main__':run()
