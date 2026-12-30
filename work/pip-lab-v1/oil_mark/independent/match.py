"""Read operator results only after independently reproducing the sealed values."""
import json
import runpy
import sys
from datetime import datetime, timezone
from pathlib import Path

base=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and __debug__
assert sys.argv[1:] in ([],['--record'])
record=bool(sys.argv[1:])
sys.argv[:]=[str(base/'check.py')]
code=runpy.run_path(sys.argv[0],run_name='__main__')
ind=code['calculate']()
sha=code['sha']
source=base.parent/'Results.json'
observed=json.loads(source.read_bytes())
lock=base.parent/'Lock.json'
for name,h in json.loads(lock.read_bytes()).items():
    assert sha(base.parents[1]/name)==h, name
expected={'order_permission':False,'percent':{},'costs':{}}
for var, key in [('proxy','printed'),('cash','cash_dividend')]:
    expected['percent'][key]=format(ind['gross_pct'][var],'.6f')
    for fee in ('standard','higher'):
        x=ind[var][fee]
        dest=expected['costs'].setdefault(fee,{}).setdefault(key,{})
        for policy in ('growth','available','surplus'):
            plan=x['spending'].get(policy)
            ledger=[]
            for yr in range(2016,2026):
                r=plan['ledger'][yr] if plan and yr>2020 else x['annual']['carry'][yr]
                div=x['oil'][policy if plan else 'carry']['dividend'] if yr==2022 else 0
                ledger.append(dict(year=yr,start=format(r['open'],'.2f'),end=format(r['end'],'.2f'),
                                   dividend=format(div,'.2f'),bills=r.get('count',0)))
            dest[policy]=dict(ledger=ledger,end=ledger[-1]['end'],first_year_hit=x['year_one']>=88000,
                              count=plan['count'] if plan else 0, paid=plan['paid'] if plan else 0,
                              hits_520k=None if plan else x['target_520k'],
                              first_miss=plan['first_miss'] if plan else None)

def compare(a,b,path=''):
    assert type(a)==type(b),path
    if isinstance(a,dict):
        assert set(a)==set(b),path
        return sum(compare(a[k],b[k],path+'/'+k) for k in a)
    if isinstance(a,list):
        assert len(a)==len(b),path
        return sum(compare(a[i],b[i],path+'/'+str(i)) for i in range(len(a)))
    assert a==b,(path,a,b)
    return 1

count=compare(expected,observed)
assert count==675
receipt={'fields_matched':count,'annual_rows':120,'archived_rows':sum(ind['original_match']['rows'].values()),
         'archived_numeric_fields':ind['original_match']['fields'],
         'sha256':{p.name:sha(p) for p in (base/'Seal.json',Path(__file__),source,lock)}}
target=base/'Match.json'
if record:
    with target.open('xb') as f:
        f.write(code['pack'](dict(utc=datetime.now(timezone.utc).isoformat(),**receipt)))
saved=json.loads(target.read_bytes())
assert saved.pop('utc')>json.loads((base/'Seal.json').read_bytes())['utc']
assert saved==receipt
print('All',count,'fields matched including 120 annual rows and 12 outcomes')
