"""No source data or network. Synthetic tests for separate affordability work."""
from affordability_check import *
from depth_contract_test import example,seal
from depth_bounds_test import reference
from copy import deepcopy


def reject(fn,*args):
    try:fn(*args)
    except Unsupported:return
    raise AssertionError('accepted bad case')


def limits():
    count=0
    for d in DEPOSITS:
        for p in (P+1,P,P-1,MINIMUM+1,MINIMUM,MINIMUM-1,1,0,-1,-231123):
            m=F(CAP-p,d+FEE)
            for epsilon in (-1,0,1):
                r=m+F(epsilon,10**25)
                t=opening(r,d)
                assert t['maximum']==p-(epsilon>0)
                assert t['original_fits']==(t['maximum']>=P)
                if t['maximum']<MINIMUM:assert t['stake']is None
                else:assert MINIMUM<=t['stake']<=P
                count+=1
        assert opening(None,d)['stake']is None
    assert opening(FIXED,DEPOSITS[-1])['maximum']==P
    assert opening(F(1,16),DEPOSITS[-1])['maximum']==721760
    assert opening(F(1,1),DEPOSITS[-1])['maximum']==-751825
    assert opening(FIXED,0)['stake']==P
    reject(opening,0.06129,0)
    reject(opening,F(0),0)
    reject(opening,FIXED,False)
    for d,want in zip(DEPOSITS,(729792,776822,823064)):
        assert cost_basis(P,FIXED,FIXED,d)['strict_gain']==want
    assert cost_basis(721760,F(1,16),F(64,1000),1521825)['total']==F(823200)-F(15,16)
    return count


def sample(tag,flip=False):
    x=example(tag)
    r=x['pools']['WSOL-USDC']
    q=Q*4 if flip else Q//4
    r.update(t0='USDC' if flip else 'WSOL',t1='WSOL' if flip else 'USDC',
             d0=6 if flip else 9,d1=9 if flip else 6,sqrt=q,
             lower=q-q//400,upper=q+q//400,liquidity=10**14)
    assert spot(x)==F(1,16)
    return x


def sold(a,b,coin,via,n):
    q=n
    for leg in chain(a['pools'],coin,via)+chain(b['pools'],coin,via,True):
        q=reference(leg,q)
        if not q:break
    return q


def run():
    n=limits()
    data={k:sample(k,i%2)for i,k in enumerate(LABELS[2:])}
    packets=[seal(k,v)for k,v in data.items()]
    for i in (0,1,2,7,15):
        z=check(packets[:i])
        assert not z['complete'] and 'cases'not in z
        assert z['coverage']['released']==i and z['coverage']['marks']==i
    z=check(packets)
    assert len(z['cases'])==144
    for c in z['cases']:
        k=str(c['start'])
        a,b=data[k+'a'],data[k+'b']
        for mode in ('original','resized'):
            probe=c[mode]
            assert probe['sale']==sold(a,b,c['coin'],c['via'],probe['amount'])
        assert c['ticket']['original_fits']==(c['deposit']<1521825)
        assert c['resized']['amount']==(P if c['ticket']['original_fits']else 721760)
    # One faulty SOL mark on exit affects all adjusted P&L but not direct gross sale.
    def lost(frame):
        d=deepcopy(frame)
        d['pools']['WSOL-USDC']=dict(ok=False,why='illustration')
        return d
    after=one_start(2,{'2a':data['2a'],'2b':lost(data['2b'])})
    assert len(after)==18
    assert all(c['result']['state']=='missing final SOL mark'for c in after if not c['via'])
    assert all(c['result']['state']=='unsupported sale'for c in after if c['via'])
    before=one_start(2,{'2a':lost(data['2a']),'2b':data['2b']})
    assert all(x['ticket']['stake']is None for x in before)
    stale=one_start(2,{'2a':data['2a'],'2b':dict(data['2b'],bank=data['2a']['bank'])})
    assert all(x['result']['state']=='unsupported interval'for x in stale)
    for delta in (899,900,1140,1141):
        x=route(data['2a'],dict(data['2b'],clock=data['2a']['clock']+delta),'RAY',False,P)
        assert (x['state']=='priced')==(900<=delta<=1140)
    thin=deepcopy(data['2a'])
    thin['pools']['WSOL-USDC']['liquidity']=1
    assert spot(thin)==F(1,16)
    assert route(thin,data['2b'],'RAY',True,P)['state']=='unsupported purchase'
    reject(check,packets[1:])
    reject(check,packets+[packets[-1]])
    reject(check,[seal('1a')]+packets)
    print({'opening_boundaries':n,'synthetic_cases':len(z['cases']),'independent_round_trips':len(z['cases'])*2})


if __name__=='__main__':run()
