"""Synthetic comparison of the directed forward and inverse implementations."""
from affordability_reconcile import agreement,LABELS
from affordability_test import sample,seal
from depth_bounds import Q
from copy import deepcopy


def check():
    frames={k:sample(k,i%2==1)for i,k in enumerate(LABELS[2:])}
    results=[]
    def run(data):
        fake=[seal(k,v)for k,v in data.items()]
        claims={k:h for k,h,_ in fake}
        def authorized(l,m,d):return d==claims
        results.append(agreement(fake,authorized)['equalities'])
    run(frames)
    first=deepcopy(frames)
    for k in ['2a','3b']:
        first[k]['pools']['WSOL-USDC']=dict(ok=False,why='synthetic omission')
    first['4b']['bank']=first['4a']['bank']
    first['5a']['pools']['JUP-USDC']['usable0']=1
    first['6b']['pools']['PYTH-WSOL']['usable0']=1
    first['7b']['pools']['RAY-WSOL']=dict(ok=False,why='synthetic refusal')
    for k in ['8b','9a']:
        row=first[k]
        row['bank']=row['clock']=None
        row['pools']={q:dict(ok=False,why='no bank')for q in row['pools']}
    run(first)
    second=deepcopy(frames)
    for i,k in enumerate(LABELS[2:]):
        row=second[k]
        q=Q*(1+i%4)
        row['pools']['WSOL-USDC'].update(sqrt=q,lower=q//2,upper=2*q)
        row['pools']['JUP-USDC'].update(sqrt=q,lower=q//2,upper=2*q,fee=0)
    run(second)
    return results


if __name__=='__main__':print('synthetic equalities per calendar',check())
