"""Check exact registration, linked records and the two clocks using only archived files."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[1]
ROOT=FIXED/'operator/coverage'
FIRST=ROOT/'first'

PINS={
    'first/Research.json':'faa74ec29cf518fe2786141c362416a57a4cde67e45962e6a0f28bd7b03d1208',
    'first/Block1.json':'a6cdfd70599d65b163d72c5e457fc80d1a55522e7ceb453ecf2f3ab13a02cdd5',
    'first/Block2.json':'f11d7227817619a7f260d5c5acd94b044c775b4aa6545dabbb030acb68afea46',
    'first/Block3.json':'227dc817f642b7d703e9aa8524e32a6a94712f01c12367d37e8f56534eb8a7df',
    'first/Discovery.json':'2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5',
    'Preflight.json':'52ee985e8308921eef619f5e5b772bde8b3e96db95bfaa0908180995b0cbfc05',
    '../study/Seals.json':'c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8'
}
SOURCES={
    'discover':'opportunity/discovery/discover.py',
    'safety':'execution/screen/public_safety.py',
    'observe':'robustness/observations/public_observations.py',
    'route':'routing/control/dispatcher.py',
    'collector':'dataset/field/collector.py',
}

def digest(path):return sha256(path.read_bytes()).hexdigest()

def unique(items):
    d={}
    for key,value in items:
        assert key not in d
        d[key]=value
    return d

def reject(value):raise ValueError('no float or non-finite field expected')

def parse(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_float=reject,parse_constant=reject)

def canonical(d):return (json.dumps(d,ensure_ascii=True,sort_keys=True,indent=1,allow_nan=False)+'\n').encode('ascii')

def read(name):
    raw=(ROOT/name).read_bytes()
    assert sha256(raw).hexdigest()==PINS[name]
    return parse(raw)

def strict(d,keys):
    assert all(type(d[k]) is int and d[k]>=0 for k in keys)

def registration():
    record=read('first/Research.json')
    test=read('Preflight.json')
    assert test['pass'] is True
    times=('sealed_us','start_us','until_us')
    strict(record,(*times,'positions','cadence','maximum_seconds'))
    assert canonical(test['config'])==canonical({k:v for k,v in record.items() if k not in times})
    assert record['scope']=='Unfunded public discovery only'
    assert (record['positions'],record['cadence'],record['maximum_seconds'])==(12,30,600)
    assert record['start_us']==record['sealed_us']+4_000_000
    assert record['until_us']==record['start_us']+600_000_000
    assert record['prior']==read('../study/Seals.json')['Observations.json']
    for key,filename in [('registered','Hypothesis.md'),('chooser','allocation.py'),('universe','headroom.py'),
                         ('reader','../study/release.py'),('scanner','../trial02.json')]:
        assert record[key]==digest(ROOT/filename)
    assert record['sources']=={k:digest(FIXED/p) for k,p in SOURCES.items()}
    scanner=ROOT.parent/'trial02'
    files=parse((ROOT.parent/'trial02.json').read_bytes())
    assert len(files)==348
    for name,pin in files.items():
        p=(scanner/name).resolve()
        assert p.is_relative_to(scanner) and digest(p)==pin
    python_sources={p.relative_to(scanner).as_posix() for p in scanner.rglob('*.py')}
    assert python_sources=={k for k in files if k.endswith('.py')}
    return record

def chain():
    discovery=read('first/Discovery.json')
    assert set(discovery)==set('activity end events halt http issues rejections'.split())
    assert discovery['halt'] is None and discovery['issues']=={} and discovery['rejections']=={}
    previous=PINS['first/Research.json']
    for i in (1,2,3):
        filename='first/Block%d.json'%i
        block=read(filename)
        assert set(block)=={'previous','events'} and block['previous']==previous
        assert len(block['events'])==4
        assert canonical(block['events'])==canonical(discovery['events'][4*i-4:4*i])
        previous=PINS[filename]
    assert previous==discovery['end'] and len(discovery['events'])==12
    return discovery

def clocks(rec,events):
    begin=rec['start_us']
    limit=rec['until_us']
    for i,e in enumerate(events,1):
        strict(e,['position','start_us','finish_us','start_ns','finish_ns','edges'])
        assert e['position']==i
        assert begin<=e['start_us']<e['finish_us']<limit
        assert e['start_us']+30_000_000<limit
    stats={}
    for unit,multiplier in [('us',10**6),('ns',10**9)]:
        starts=[e['start_'+unit] for e in events]
        ends=[e['finish_'+unit] for e in events]
        gaps=[b-a for a,b in zip(starts,starts[1:])]
        durations=[b-a for a,b in zip(starts,ends)]
        assert len(gaps)==11 and all(a<b for a,b in zip(ends,starts[1:]))
        assert 0<min(durations)<=max(durations)<30*multiplier
        assert ends[-1]-starts[0]<600*multiplier
        if unit=='ns':assert min(gaps)>=30*multiplier
        stats[unit]={'minimum_gap':min(gaps),'maximum_gap':max(gaps),
                     'shortest_capture':min(durations),'longest_capture':max(durations),
                     'first_to_last':ends[-1]-starts[0]}
    stats['first_delay_us']=events[0]['start_us']-begin
    stats['remaining_us']=limit-events[-1]['finish_us']
    return stats

def independent_bound(events):
    # An extra requires a new name outside the final control on a screen with a repeat
    # after position one. Ignore every other protection. This relaxed bound suffices.
    control=set()
    pool_owner={}
    coin_pool={}
    for i,e in enumerate(events,1):
        assert e['state']==e['health']['state']=='partial'
        assert set(e)==set('position start_us finish_us start_ns finish_ns rows health state baseline chosen edges'.split())
        assert e['baseline']==e['chosen'] and e['edges']==0
        for name in ('baseline','chosen'):
            assert type(e[name]) is list and len(set(e[name]))==len(e[name])==3
            assert all(type(k) is int and k>0 for k in e[name])
        assert type(e['rows']) is list and 3<=len(e['rows'])<=180
        for field in ('coin','pool'):
            assert len(set(r[field] for r in e['rows']))==len(e['rows'])
        by_coin={r['coin']:r for r in e['rows']}
        for r in e['rows']:
            assert set(r)==set('coin pool tier canonical direct ready surge valid'.split())
            strict(r,('coin','pool','tier'))
            assert all(type(r[k]) is bool for k in ('canonical','direct','ready','surge','valid'))
            assert r['valid'] and r['tier'] in (0,1,2,3)
            c,p=r['coin'],r['pool']
            # Contiguous first-use ordinals and one observed pair per token in this record.
            if c not in coin_pool:assert c==len(coin_pool)+1
            if p not in pool_owner:assert p==len(pool_owner)+1
            assert coin_pool.setdefault(c,p)==p and pool_owner.setdefault(p,c)==c
        assert all(by_coin[k]['tier']>=1 for k in e['baseline'])
        control.update(e['baseline'])
    prior=set()
    repeats=[]
    active=[]
    names=set()
    for e in events:
        eligible={r['coin'] for r in e['rows'] if r['canonical'] and r['tier']>=1}
        outsider=eligible-control
        names.update(outsider)
        if outsider:active.append(e['position'])
        if prior.intersection(e['baseline'][1:]):repeats.append(e['position'])
        prior.update(e['baseline'])
    assert set(active).isdisjoint(repeats)
    return dict(tokens=len(coin_pool),pools=len(pool_owner),control=len(control),new_choices=0,
                active_names_outside_final_control=len(names),outsider_screens=active,
                repeat_nonlead_screens=repeats,relaxed_upper_bound=0)

def verify():
    if not __debug__:raise RuntimeError('assertions must be enabled')
    r=registration()
    data=chain()
    stats=clocks(r,data['events'])
    claim=independent_bound(data['events'])
    return dict(sha256=PINS,registered_scanner_files=348,blocks=3,clocks=stats,claim=claim)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
