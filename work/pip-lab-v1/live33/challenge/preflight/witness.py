"""PIP-470. Attainability only. Verify one synthetic stream against both releases."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
import json,runpy,sys

HERE=Path(__file__).resolve().parent
SRC=runpy.run_path(str(HERE/'synthetic.py'))
ROOT=SRC['IDEAS']
PINS={
    'challenger.py':'8f2af3cef0b4aef074e088558e8fd303e9605d9b52db0074e14d875420d9ff6f',
    'validated.py':'22fce0433550d555be6c5bbff5e0d6a8659287c896e17dad0249a34c9407796a',
    'residual/custody.py':'0d19662a10465b5f7535b32095a5a0366674f0a0cabe2ab6efe89e536b8ef671',
    'residual/signal.py':'2b93ed9d4ef4fc5216ae96e6623c18406935896c10f4132ffa440cb526dd1d15',
    'critic/books.py':'f17fedf5136f92424c5a796bf63a034fa49999330988ef589dbe633a44761b44',
    'critic/endpoint.py':'e5247eb31066bf0fb8ea70b19aa664369e4fbd4a2dd71298dacaf4f90fbcc6f7',
}

def audit(r,wanted):
    assert r['synthetic'] and not r['real_authority'] and r['fresh_sales']==0
    assert not any(r[k] for k in ['withheld','outstanding','unresolved','causes'])
    assert r['at_hour']==8736 and r['result']['passed']
    log,legs=r['reviews'],r['records']
    assert [x['d'] for x in log]==list(range(0,8736,6))
    assert all(x['known_by']==x['d']*3600+1800 and x['kucoin']==x['binance'] for x in log)
    assert [(x['d'],*x['kucoin']) for x in log if x['status']=='admitted']==wanted
    assert all(x['prior_ok']==(True,)*4 for x in log if x['status']=='admitted')
    assert Counter(x['status'] for x in log)=={'blank':1164,'late':1,'admitted':291}
    assert (log[-1]['status'],log[-1]['kucoin'])==('late',('TAO',24))
    cash={k:Q(8) for k in SRC['ARMS']}
    floors=[[] for _ in range(4)]
    assert len(legs)==4*len(wanted)
    for i,(d,s,h) in enumerate(wanted):
        rows=legs[4*i:4*i+4]
        assert {(x['feed'],x['micro']) for x in rows}==cash.keys()
        for x in rows:
            arm=x['feed'],x['micro']
            assert (x['d'],x['symbol'],x['hours'],x['entry'],x['exit'],x['status'])==(d,s,h,d+1,d+25,'sold')
            assert Q(x['cap'])==min(Q(62,100),cash[arm]/10)
            assert 0<Q(x['debit'])<=Q(x['cap']) and Q(x['net'])==Q(x['credit'])-Q(x['debit'])
            cash[arm]+=Q(x['net'])
        floors[d//2184].append(min(Q(x['net']) for x in rows))
    assert cash==r['retained_cash'] and len(set(cash.values()))==4
    assert tuple(map(len,floors))==r['result']['counts']==(73,73,73,72)
    assert tuple(sum(v)-max(0,max(v)) for v in floors)==r['result']['protected']
    assert all(v>0 for v in r['result']['protected'])

def verify():
    for name,pin in PINS.items():
        assert sha256((ROOT/name).read_bytes()).hexdigest()==pin,name
    original=runpy.run_path(str(ROOT/'challenger.py'))
    fixed=runpy.run_path(str(ROOT/'validated.py'))
    wanted=SRC['expected']()
    first=original['challenge'](SRC['frames'](),synthetic=True)
    audit(first,wanted)
    seen={}
    clock=[None]
    def observed(key,pin):
        assert key not in seen
        if key.startswith('review/'):
            d=int(key.split('/')[1])
            assert clock[0]==d-1 and pin==fixed['seal'](first['reviews'][d//6])
        seen[key]=pin
    def timed():
        for t,rows in enumerate(SRC['frames'](),-168):
            clock[0]=t
            yield rows
    final=fixed['challenge'](timed(),synthetic=True,observe=observed)
    assert len(seen)==1458 and fixed['verify_export'](final,seen)
    assert first==final
    for key,table in [('decisions','reviews'),('bookings','records')]:
        assert seen[key]==fixed['seal'](first[table])
    # Replace first admission with a plausible blank and drop all four records.
    # Alter the cash total and objective as well, leaving the original observer untouched.
    fake=deepcopy(final)
    x=fake['reviews'][0]
    x.update(kucoin=('',0),binance=('',0),status='blank')
    del x['prior_ok']
    for row in fake['records'][:4]:
        fake['retained_cash'][row['feed'],row['micro']]-=row['net']
    del fake['records'][:4]
    fake['result']=original['endpoint'](fake['reviews'],fake['records'],fake['retained_cash'])
    assert fake['result']['counts']==(72,73,73,72) and fake['result']['passed']
    failures=[]
    for evidence in (seen,dict(seen,bookings=fixed['seal'](fake['records']))):
        try:
            fixed['verify_export'](fake,evidence)
        except ValueError as e:
            failures.append(str(e))
    assert failures==['bookings differ from receipt','unmatched decision receipt']
    return dict(synthetic=True,fresh_sales=0,status='HOLD',pins=PINS,
                decisions=seen['decisions'],bookings=seen['bookings'],pre_entry_observations=len(seen)-2,
                joint_counts=list(final['result']['counts']),arm_sales=len(final['records']),
                protected_usd=[str(v) for v in final['result']['protected']],
                separate_cash_usd={f+'_'+str(m):str(x) for (f,m),x in final['retained_cash'].items()},
                original_and_validated_agree=True,original_omission_accepted=True,rejections=failures)

if __name__=='__main__':
    out=json.dumps(verify(),indent=2)+'\n'
    if sys.argv[1:]==['--record']:
        with (HERE/'Witness.json').open('x',encoding='ascii',newline='\n') as f:
            f.write(out)
    print(out)
