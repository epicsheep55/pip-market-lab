"""Isolated, conditional comparison. No market prices or account access."""
from pathlib import Path
from hashlib import sha256
import sys,json
from collections import Counter

HERE=Path(__file__).resolve().parent
PLAN='c2219a3d0c6686282d7b63c89e642172696b4d73a5b374c1de68787084020517'
EARLIER='d772bef7b90bf22aedaa438c5f813b3311f6ec17d2dac305d897ce4909dab173'
PAGE='4d21745b20ab040c1071fa92323b1aab9e81ed86096a09e5114104c0d2cedfb9'
PROPS=(420000,620000,725690,817000)
NETWORK=(0,5000,21000,50000)
ENDPOINTS=(0,25,30,125)

def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def terms(p,b,s,timing):
    assert timing in ('add','deduct')
    if timing=='add':
        return p*(10000-s),10000*(10000+b)
    return p*(10000-s)*(10000-b),10000**3

def price(p,fee,b,s,timing):
    assert all(type(x)==int for x in (p,fee,b,s))
    assert p>0 and fee>=0 and fee%25==0 and 0<=b<10000 and 0<=s<10000
    # 2 × $60/1e9 expressed in millionths per lamport = 3/25
    debit=p+3*fee//25
    a,d=terms(p,b,s,timing)
    gross=10070*a//d
    step=((debit+1)*d+a-1)//a-10000
    assert step>=0 and a*(9999+step)//d<=debit<a*(10000+step)//d
    limit=((gross-p)*25-1)//3 if gross>p else None
    if limit is not None:
        assert 0<=limit and limit*3<(gross-p)*25<=(limit+1)*3
    assert (gross-debit>0)==(step<=70)==(limit is not None and fee<=limit)
    return dict(gross=gross,net=gross-debit,minbp=step,maxfee=limit)

def grid(p,kind):
    top=price(p,21000,30,30,kind)
    prev={}
    n=0
    kept=0
    last=0
    for b in range(30,126):
        left=None
        for s in range(30,126):
            r=price(p,21000,b,s,kind)
            assert r['net']<=top['net'] and r['minbp']>=top['minbp']
            for v in [left,prev.get(s)]:
                if v:
                    assert r['gross']<=v['gross'] and r['minbp']>=v['minbp']
            n+=1
            kept+=r['net']>0
            left=prev[s]=r
            last=r
    return dict(pairs=n,positive=kept,low_net=last['net'],high_net=top['net'],
                minimum_rise_bp=top['minbp'],maximum_rise_bp=last['minbp'])

def check_tests():
    # With no pool fee, the net of a 60 bp movement on 42 cents and the
    # conditional network charge ties exactly, making the next bp mandatory.
    assert price(420000,21000,0,0,'add')['minbp']==61
    assert price(420000,0,0,0,'add')['maxfee']==24499
    assert price(420000,0,0,0,'deduct')['net']==2940
    assert price(420000,5000,125,125,'add')['maxfee'] is None
    for numbers in [(0,0,0,0),(1,0,0,10000),(1,0,-1,0),(1,False,0,0),(1,1,0,0)]:
        try:price(*numbers,'add')
        except AssertionError:pass
        else:raise AssertionError('invalid input')
    return 9

def build():
    assert __debug__
    src=HERE.parent/'fee_model'/'Cases.json'
    assert digest(src)==EARLIER and digest(HERE/'Plan.md')==PLAN
    assert digest(HERE.parents[2]/'outputs'/'Pip-Day'/'Costs.html')==PAGE
    existing=json.loads(src.read_bytes())['rows']
    assert {v['p']for v in existing.values()}==set(PROPS[:3])
    matrix={}
    tests=check_tests()
    ranges={}
    for p in PROPS:
        for timing in ('add','deduct'):
            ranges[f'{p}_{timing}']=grid(p,timing)
            for n in NETWORK:
                for b in ENDPOINTS:
                    for s in ENDPOINTS:
                        k=f'{p}_{n}_{b}_{s}_{timing}'
                        matrix[k]=price(p,n,b,s,timing)
    assert len(matrix)==512
    for p,prop in zip(PROPS[:3],(420000,620000,820000),strict=True):
        for f in (21000,50000):
            old=existing[f'{prop}_none_{f}_{f}']
            for mode in ('add','deduct'):
                ctrl=matrix[f'{p}_{f}_0_0_{mode}']
                assert old['minbp']==ctrl['minbp'] and old['net2'][0]==ctrl['net']*2
    return dict(plan=PLAN,prior=EARLIER,calculator=PAGE,source=digest(Path(__file__)),tests=tests,rows=matrix,ranges=ranges)

if __name__=='__main__':
    action,h=sys.argv[1:]
    assert action in ('record','check') and digest(Path(__file__))==h
    data=build()
    f=HERE/'Theory.json'
    raw=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    if action=='record' and not f.exists():
        with f.open('xb')as dest:
            dest.write(raw)
    assert f.read_bytes()==raw
    print(digest(f),len(data['rows']),sum(a['pairs']for a in data['ranges'].values()))
    for p in PROPS:
        print(p,data['rows'][f'{p}_21000_30_30_add'],data['ranges'][f'{p}_add'])
