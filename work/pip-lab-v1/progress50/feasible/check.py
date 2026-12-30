"""Join two independent decisions, review states, cash books and counterfactuals by economic key."""
import sys
from pathlib import Path
from fractions import Fraction as F
sys.path.insert(0,str(Path(__file__).resolve().parent))
from accounts_b import *
C=HERE/'evidence/round20/calculator'
A='deec620551be221ad6e80aec6213241fd05925615f964c4f271d9a07a74f957c'
B='bf3b1fc0232aff3f46f679c2ec06985bf82077a4e0f795a965aeb1f2f1782fd7'
E='730a49a169a76e8ef3430330b3774deefc4954b5048a39de673d3974eb82af69'
def unique(folder,stem,names):
    index={}
    for r in rows(folder/(stem+'.csv')):
        key=tuple(r[f] for f in names.split())
        assert key not in index,(stem,key)
        index[key]=r
    return index
def pair(stem,keys,other=None):
    mine=unique(N,stem,keys)
    theirs=unique(C,stem,other or keys)
    assert mine.keys()==theirs.keys()
    return mine,theirs
def sync():
    assert hashed(N/'Receipt.json')==A and hashed(C/'Summary.json')==B and hashed(C/'Frozen.json')==E
    a=data(N/'Receipt.json')
    b=data(C/'Summary.json')
    assert hashed(N/'Account-inputs-b.json')==a['accounts'] and data(N/'Account-inputs-b.json')==provenance()
    for where,files in ((N,a['files']),(C,b['outputs']),(C,data(C/'Frozen.json')['outputs'])):
        for name,h in files.items():assert hashed(where/name)==h
    assert not b['failures'] and not b['missing'] and not b['unresolved']
    assert a['passed']==b['passed']==dict(daily=False,continuation=False)
    choices,other=pair('Choices','period micro decision','period micro decision_utc')
    changed=[]
    for k,r in choices.items():
        p,m,d=k
        q=other[k]
        assert (r['initial'],r['chosen'])==(q['original'],q['symbol'])
        if m=='200':
            base=choices[p,'0',d]
            assert (r['initial'],r['chosen'])==(base['initial'],base['chosen'])
            if r['eligible']!=base['eligible']:
                old,new=map(lambda t:set(t['eligible'].split('|')),(base,r))
                assert old-new=={'BNB'} and not new-old
                changed.append(d)
    assert len(changed)==2 and len(choices)==7168
    keys='period mode micro'
    reviews,other=pair('Reviews',keys+' decision')
    states=Counter()
    for k,r in reviews.items():
        q=other[k]
        assert r['original']==q['original'] and r['symbol']==q['symbol']
        src=choices[archive(k[0]),k[2],k[3]]
        assert (src['initial'],src['chosen'])==(r['original'],r['symbol'])
        if r['status']!=q['status']:
            assert not r['symbol'] and r['status']=='blank'and q['status']in ('busy','late')
            states['blank_'+q['status']]+=1
        else:states[r['status']]+=1
    assert states.total()==len(reviews)==16720
    assert states['open']==3 and states['bought']==1708
    sales,other=pair('Sales',keys+' decision')
    assert {k for k,r in reviews.items()if r['status']=='bought'}==sales.keys()
    balances=defaultdict(lambda:D(8))
    income=defaultdict(Counter)
    for k,r in sorted(sales.items()):
        key=k[:3]
        q=other[k]
        for f in ('symbol','entry','exit','reason'):assert r[f]==q[f]
        for f in ('units','buy','sell','debit','credit','net','settled','extended','cap'):assert D(r[f])==D(q[f])
        assert r['symbol']==reviews[k]['symbol'] and r['prior']==reviews[k]['original']
        assert D(r['debit'])<=D(r['cap'])==v.terms(balances[key])==D('0.62')
        net=D(r['credit'])-D(r['debit'])
        balances[key]+=net
        assert balances[key]==D(r['settled']) and D(r['net'])==net
        income[key][r['symbol']]+=F(net)
    accounts,other=pair('Accounts',keys)
    assert len(accounts)==12 and accounts.keys()==balances.keys()
    alias=dict(asset='asset_net',best='best_sale',common='retained',added='new_entries',added_net='new_net',change_common='retained_delta',opener='failed_open')
    fields='sales cash no_best no_asset drawdown positive stops control passive missing unresolved lower_cap foregone foregone_net delta'.split()
    for k,r in accounts.items():
        q=other[k]
        assert r['top']==q['best_asset'] and D(r['cash'])==balances[k]
        assert bool(int(r['clear']))==(not q['failed_checks'])
        assert not any(D(q[f])for f in ('missing','unresolved','outstanding_debit','lower_cap'))
        for f in [*fields,*alias]:assert D(r[f])==D(q[alias.get(f,f)]),(f,k)
        assert D(r['added_net'])-D(r['foregone_net'])+D(r['change_common'])==D(r['delta'])
        if k[0]!='recent':assert D(r['cash'])<D(r['control'])
    z=unique(N,'Zec','decision')
    assert len(z)==65
    lost=[(t,r)for (t,),r in z.items()if r['ok']=='False']
    assert len(lost)==62
    assert all(r['explanation']=='minimum_tokens'and D(r['debit_at_minimum'])>TICKET for _,r in lost)
    subst={}
    for d,r in lost:
        key='recent','continuation','0',d
        assert r['new_choice']==reviews[key]['symbol']
        if r['new_choice']:
            subst[d]=dict(name=r['new_choice'],state=reviews[key]['status'],net=sales.get(key,{}).get('net'))
    assert len(subst)==3 and sum(r['state']=='bought'for r in subst.values())==1
    base=HERE/'mix/Result.json'
    assert hashed(base)=='0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db'
    checks=[]
    for (p,e,m),v1 in sorted(income.items()):
        if p!='later':continue
        prior=data(base)['tests'][m]
        for w,t in ((F(19,20),'simple'),(F(prior['weight_zec']),'upper')):
            score=sum(v1.values())-v1['ZEC']*w-v1['SOL']*(1-w)
            assert score<F(prior[t])
            checks.append(dict(mode=e,fee=m,method=t,score=str(score),prior=prior[t]))
    return dict(first=A,second=B,frozen=E,checker=hashed(N/'check.py'),choices=len(choices),eligibility_diff=changed,
      reviews=len(reviews),state_counts=dict(states),sales=len(sales),accounts=len(accounts),substitutes=subst,limits=checks,passed=a['passed'])
if __name__=='__main__':
    mode,=sys.argv[1:]
    assert __debug__ and mode in ('save','verify')
    report=sync()
    print(keep(N/'Agreement.json',pack(report),mode=='save'),report['state_counts'],report['substitutes'])
