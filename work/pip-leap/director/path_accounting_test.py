"""Synthetic tests. No observed data."""
from depth_contract_test import example,seal
from depth_bounds_test import reference
from depth_bounds import Unsupported,Q,P,chain
from path_accounting import *
from itertools import product
from copy import deepcopy


def must_fail(fn,*args):
    try:fn(*args)
    except Unsupported:return
    raise AssertionError('expected refusal')


def contrast():
    cases=0
    for qd,qv,yd,yv in product((1,2,723662,2**63+1),(1,2,800003,2**63+5),
                              (1,2,6129,6130,729792,823064),(1,6129,729791,823063)):
        out=symmetric(qd,qv,yd,yv)
        a=out['amount'];r=out['rate']
        assert (a+r)==yd-yv
        swapped=symmetric(qv,qd,yv,yd)
        assert swapped['amount']==-a and swapped['rate']==-r
        assert (a>0)==(qd>qv) and (r>0)==(yd*qv>yv*qd)
        if yd==yv:assert out['extra_lamports_strict']is None
        else:assert out['extra_lamports_strict']==(abs(yd-yv)*100000-1)//6129
        cases+=1
    assert symmetric(1000,999,823064,823063)['extra_lamports_strict']==16
    assert symmetric(1,1,6130,1)['extra_lamports_strict']==99999
    for bad in [True,None,0,-1,3.5,'1']:
        for i in range(4):
            args=[1]*4
            args[i]=bad
            must_fail(symmetric,*args)
    return cases


def direct_oracle(a,b,tok,via):
    q=P
    for leg in chain(a['pools'],tok,via)+chain(b['pools'],tok,via,True):
        q=reference(leg,q)
        if q is None:return None
    return q


def exercise():
    frames={t:example(t)for t in LABELS}
    for k,x in frames.items():
        for j,rec in enumerate(x['pools'].values()):
            rec['fee']=[0,1,250,2500][(j+int(k[0]))%4]
            rec['sqrt']=Q+Q*(1+(int(k[0])+j+int(k[-1]=='b'))%7)//10000
    cases=[seal(k,v)for k,v in frames.items()]
    for i in range(18):
        must_fail(end_only,cases[:i])
    must_fail(end_only,cases+[cases[0]])
    base=end_only(cases)
    assert base==end_only(reversed(cases))
    count=0
    for cell in base['rows']:
        i=str(cell['start'])
        a=frames[i+'a']
        for phase in ('same','later'):
            b=a if phase=='same' else frames[i+'b']
            assert cell[phase]['matched']
            for via in (False,True):
                route=cell[phase]['via' if via else 'direct']
                assert route['proceeds']==direct_oracle(a,b,cell['token'],via)
                count+=1
    # A single bridge failure invalidates all three timed bridge sales, not direct sales.
    def modify(label,op):
        arr=list(cases)
        changed=deepcopy(frames[label])
        op(changed)
        arr[LABELS.index(label)]=seal(label,changed)
        return arr
    m=lambda x:x['pools'].update({'WSOL-USDC':dict(ok=False,why='reserved test')})
    removed=end_only(modify('4b',m))
    assert removed['counts']['later']['unpaired']==3 and removed['counts']['same']['unpaired']==0
    affected=[x for x in removed['rows']if x['start']==4]
    assert all('proceeds'in x['later']['direct'] and 'reason'in x['later']['via']for x in affected)
    assert all(x['same']==y['same']for x,y in zip(base['rows'],removed['rows']))
    # Simulate a missing entry instead of a bad exit.
    removed=end_only(modify('4a',m))
    assert removed['counts']['later']['unpaired']==removed['counts']['same']['unpaired']==3
    # A sell-side vault rejects an unchanged return but the next sale can survive.
    def bad_unchanged(x):
        r=x['pools']['PYTH-USDC']
        r['usable0' if r['t0']=='USDC' else 'usable1']=1
    removed=end_only(modify('5a',bad_unchanged))
    assert removed['counts']['same']['unpaired']==1 and removed['counts']['later']['unpaired']==0
    # A stale bank must not leak a price, including when token balances are present.
    stale=end_only(modify('9b',lambda x:x.update(bank=frames['9a']['bank'])))
    assert stale['counts']['later']['unpaired']==3
    must_fail(end_only,modify('2a',lambda x:x.update(clock=x['clock']+92)))
    return count


if __name__=='__main__':
    print({'invented_pairs':contrast(),'independent_integer_checks':exercise()})
