"""Compare choices, quantities, settlement and differences using independent records. No web work."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from costs import *
C=HERE/'evidence/round21/calculator'
FIRST='74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9'
SECOND='46c5ad792dd7ab2463241cfa28e10aa65a7756d08b988256ad2c05182c193e51'
ATTR='8220bc78d49947dacf123a413eb9a9a7b5da687e3c8714f78f73d44aba2463fb'
def unique(path,fields):
    index={}
    for r in rows(path):
        k=tuple(r[f]for f in fields.split())
        assert k not in index
        index[k]=r
    return index
def join(name,fields,alt=''):
    a=unique(X/(name+'.csv'),fields)
    b=unique(C/((alt or name)+'.csv'),fields)
    assert a.keys()==b.keys()
    return a,b
def record():
    assert hashed(X/'Receipt.json')==FIRST and hashed(C/'Receipt.json')==SECOND
    assert hashed(X/'Stop.json')=='9ca897edd499a5a5a8e80a92f97c8b5ba1bf2da629e06fcd200dba1dcd734ccc'
    assert data(X/'Stop.json')['script']==hashed(X/'stop.py')
    assert hashed(C.parent/'Attribution.csv')==ATTR
    a,b=data(X/'Receipt.json'),data(C/'Receipt.json')
    assert a['inputs']==hashed(X/'Cost-inputs.json') and data(X/'Cost-inputs.json')==audit()
    assert not b['failures']and not b['missing']and not b['unresolved']
    assert b['consistent_advantage']==a['passed']
    assert hashed(C/'Frozen.json')==b['inputs']['evidence/round21/calculator/Frozen.json']
    for p,files in ((X,a['files']),(C,b['outputs']),(C,data(C/'Frozen.json')['outputs'])):
        for k,u in files.items():assert hashed(p/k)==u
    schedule=unique(C/'Choices.csv','decision_utc')
    offered=unique(C/'BinanceIdeas.csv','decision_utc rule')
    assert len(offered)==15584 and len(schedule)==1948
    for r in rows(X/'Picks.csv'):
        assert all(r[s]==schedule[r['decision'],][s] for s in SOURCES2)
    for r in rows(X/'Options.csv'):
        assert all(r[s]==offered[r['decision'],s]['symbol']for s in r if s.startswith('ideas/'))
    key='window signal execution mode micro'
    ac,ref=join('Accounts',key)
    rv,flags=join('Reviews',key+' decision')
    sl,tx=join('Sales',key+' decision')
    assert (len(ac),len(rv),len(sl))==(32,38976,3168)
    counts=Counter()
    dates=defaultdict(dict)
    settled=defaultdict(lambda:D(8))
    op=Counter()
    for k,r in rv.items():
        t=flags[k]
        assert r['symbol']==t['symbol']==schedule[r['decision'],][r['signal']]
        assert t['status']==r['status'] and (k in sl)==(r['status']=='bought')
        counts[r['status']]+=1
    for k,r in sorted(sl.items()):
        t=tx[k]
        for field in ('symbol','entry','exit','reason'):assert t[field]==r[field]
        for field in ('units','buy','sell','debit','credit','net','settled','extended','cap'):assert D(r[field])==D(t[field])
        settled[k[:-1]]+=D(r['credit'])-D(r['debit'])
        assert D(r['settled'])==settled[k[:-1]]
        dates[k[:-1]][r['entry'],r['symbol']]=D(r['units']),r['exit'],r['reason']
        op[k[:-1]]+=int(r['extended'])
    full,effective=0,0
    for k,r in ac.items():
        t=ref[k]
        for field in ('cash','passive','sales','no_best','no_asset','drawdown','positive','stops','extensions','unresolved','missing'):
            assert D(t[field])==D(r[field])
        assert D(r['cash'])==settled[k] and op[k]==int(r['extensions'])
        assert int(r['refused_close'])==int(t['failed_close'])and int(r['refused_open'])==int(t['failed_open'])
        assert r['top']==t['best_asset']and D(t['outstanding_debit'])==0
        if k[0]=='full':
            full+=1
            effective+=D(r['no_asset'])>8
    compare=[]
    for t in rows(C.parent/'Attribution.csv'):
        w,mode,m=t['window'],t['mode'],t['micro']
        keys={u[0]+v1[0]:(w,u,v1,mode,m)for u,v1 in product(SOURCES2,repeat=2)}
        y={label:settled[k]for label,k in keys.items()}
        kk,bb=dates[keys['kk']],dates[keys['bb']]
        common=kk.keys()&bb.keys()
        for label,amt in y.items():assert D(t[label])==amt
        for f,left,right in [('delta','kk','bb'),('signal_first','kk','bk'),('execution_second','bk','bb'),
                              ('execution_first','kk','kb'),('signal_second','kb','bb')]:
            assert D(t[f])==y[right]-y[left]
        assert len(common)==int(t['matched_entries'])
        for f,idx in [('units',(0,)),('exits',(1,)),('exit_reason',(1,2)),('units_exit',(0,1)),('units_exit_reason',(0,1,2))]:
            assert int(t[f])==sum(all(kk[c][j]==bb[c][j]for j in idx)for c in common)
        compare.append([w,mode,m])
    assert len(compare)==8
    return dict(program=hashed(X/'check.py'),primary=FIRST,secondary=SECOND,stop=hashed(X/'Stop.json'),attribution=ATTR,
          elections=len(schedule),votes=len(offered),accounts=len(ac),reviews=len(rv),sales=len(sl),
          decisions=counts,extensions=sum(op.values()),bridges=compare,full=full,profitable_without_strongest_asset=effective,
          passed=a['passed'])
if __name__=='__main__':
    op,=sys.argv[1:]
    assert op in ('save','verify')
    result=record()
    print(keep(X/'Agreement.json',pack(result),op=='save'),result['decisions'],result['extensions'],result['profitable_without_strongest_asset'])
