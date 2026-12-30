"""Verify the one delayed price without network access or execution."""
from datetime import datetime, timezone
import hashlib, json, sys
from pathlib import Path
from decimal import Decimal
F=Path(__file__).resolve().parent
def sha(k):
    p=F/k
    assert p.is_file()and p.resolve()==p
    return hashlib.sha256(p.read_bytes()).hexdigest()
def load(k):return json.loads((F/(k+'.json')).read_bytes())
def dt(s):
    d=datetime.fromisoformat(s)
    assert d.tzinfo==timezone.utc
    return d
def make():
    assert sha('Pair.md')=='7cd224c168cea408bb54798d0879109fe6f070840585e13129caa5f949527482'
    assert sha('pair.py')=='61b3cfe8ee3b1e69c9ae0d1db3b33fd196bd78a57ea3ba6560d1d1e2bc91814d'
    a,b,c=map(load,['initial','back','later'])
    last=None
    labels=set(load('Filtered')['allowed'])
    for k,r in zip(('initial','back','later'),(a,b,c)):
        request=load(k+'-requested')
        assert request['ok'] is False
        assert all(r[x]==request[x] for x in request if x!='ok')
        assert r['stage']==k and r['parent']==last and r['reader']==sha('pair.py')and r['plan']==sha('Pair.md')
        last=sha(k+'.json')
        if not r['ok']:
            assert k=='later'
            continue
        assert 0<=(dt(r['finish'])-dt(r['start'])).total_seconds()<10
        assert r['transaction']is False and r['http']==200 and all(r['complete_fields'].values())
        assert all(type(r[x])is int and r[x]>0 for x in ('minimum','expected','tolerance','input_units'))
        assert r['tolerance']==75 and abs(r['expected']*9925-r['minimum']*10000)<=10000
        assert r['labels']and r['allowed_labels']==(set(r['labels'])<=labels)
    assert a['input_units']==500000 and a['minimum']==395910==b['input_units']and b['minimum']==491351
    assert a['input_mint']==b['output_mint']and a['output_mint']==b['input_mint']
    assert dt(a['finish'])<dt(b['start'])<=dt(b['finish'])<dt(c['start'])
    assert c['start'].startswith('2026-12-29T22:25:')
    result={'minimum_units':a['minimum'],'buy_micro_usdc':a['input_units'],'immediate_floor':b['minimum'],
            'diagnostic_only':True,'eligible_pairs':0,'forward_trades':0,'fees_known':False,
            'delayed_floor':None,'delayed_expected':None,'difference_micro_usdc':None,
            'unsupported_labels':None,'received_after_seconds':None,'pin':last}
    if c['ok']:
        assert c['finish'].startswith('2026-12-29T22:25:')
        assert b['input_units']==c['input_units'] and b['input_mint']==c['input_mint'] and b['output_mint']==c['output_mint']
        delay=dt(c['finish'])-dt(a['finish'])
        result.update(delayed_floor=c['minimum'],delayed_expected=c['expected'],
                     difference_micro_usdc=c['minimum']-a['input_units'],
                     unsupported_labels=sorted(set(c['labels'])-labels),
                     received_after_seconds=str(Decimal(delay.seconds)+Decimal(delay.microseconds)/1000000))
    return result
if __name__=='__main__':
    assert sys.flags.isolated and sys.version_info[:2]==(3,12)and __debug__
    op,=sys.argv[1:]
    assert op in ('write','verify')
    f=F/'Rehearsal.json'
    obj=make()
    b=(json.dumps(obj,indent=2,sort_keys=True)+'\n').encode()
    assert f.resolve()==f
    if op=='write':
        with f.open('xb')as stream:stream.write(b)
    assert f.read_bytes()==b
    print(obj)
