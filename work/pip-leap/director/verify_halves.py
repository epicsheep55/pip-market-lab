"""Compare the independent same-half reproduction against the named release, without using its implementation."""
from exit_halves import F,replay,verified,D,LOCK,PRICES
import hashlib,json
from statistics import mean,median
from collections import Counter
OUR='04c1b6bcf01b8df21149ccc32c789ce5e53bd629c4df38aef3ad351eafa29390'
THEIR='33f74bedb326b53498adaf78250a4aaaa2146db84a80cf8dfd6490bc143a34e1'
def confirm():
    data,bounds=replay()
    part=lambda k:'a' if k['start']<bounds['boundary']else 'b'
    packet=(json.dumps(data,sort_keys=True,default=str,indent=2)+'\n').encode()
    assert hashlib.sha256(packet).hexdigest()==OUR
    assert (D/'Exit-halves.json').read_bytes()==packet
    published=verified(D.parent/'architecture'/'exit_lab'/'exits-b.json',THEIR)
    assert published['through']=='b' and published['lock']==LOCK
    assert published['source']=={'prices-a.json':'3c9d6cd34c69a00725dbcb07a21d0f5c06bcd86728211b3e890df65548fd4e60','prices-b.json':PRICES}
    outputs=Counter()
    seen=set()
    def check(a,b,start):
        assert a['net']*100000==b['net']
        assert a['exit']==b['why'] and a['rechecks']==b['rejected']
        assert b['tiers']==a['first']+a['second'] and b['checks']==b['tiers']+b['rejected']
        for raw,src in zip(a['events'],b['sales'],strict=True):
            assert raw==[start+300*(src['bar']+int(src['where']!='open')),src['action'],src['shares'],src['usd']],(raw,src)
            outputs['tranches']+=1
        outputs['exits']+=1
    def key(x):
        return x['rule']+('-existing' if x['existing'] else '-new')
    scenarios={'standard':'base','stress':'adverse'}
    names={'original':'short','longer':'legacy','mark':'mark','staged':'staged'}
    joins={(k,r['start'],r['asset']):r for k,v in data.items() for r in v}
    assert len(joins)==sum(map(len,data.values()))
    for official in published['records']:
        src=official['entry']
        local=joins.pop((key(official),src['start'],src['asset']))
        assert official['part']==part(local) and src['start']==src['at']+300
        identifier=key(official),official['id']
        assert identifier not in seen
        seen.add(identifier)
        assert src['locked']==local['bond'] and src['amount_in']==local['amount_in']
        check(local['old'],official['original'],src['start'])
        outputs['lots']+=1
        if 'excluded' in local:
            assert local['excluded']=='time' and official['status']=='late'
            outputs['late']+=1
            continue
        assert official['status']=='ready'
        for group,alias in scenarios.items():
            for panel,m in names.items():
                check(local[alias][m],official[group]['results'][panel],src['start'])
            for pub,own in [('ideal','ideal'),('ideal_without_storage','no_deposit')]:
                assert local[alias]['staged'][own]*100000==official[group][pub]
                outputs['ceilings']+=1
    assert not joins and set(data)=={key(t) for t in published['summary']}
    assert len(published['summary'])==30==len({(key(t),t['part'])for t in published['summary']})
    for section in published['summary']:
        series=[r for r in data[key(section)] if section['part']in ('both',part(r))]
        assert not section['unresolved']
        assert section['status']==Counter('late'if 'excluded'in x else 'ready'for x in series)
        matched=[x for x in series if 'excluded' not in x]
        assert section['common']==len(matched) and section['original']==len(series)
        for group,alias in scenarios.items():
            stats=section[group]
            q={k:[x[alias][m]['net'] for x in matched] for k,m in names.items()}
            for n,u,v in [('wait','longer','original'),('basis','mark','longer'),('part','staged','mark'),('total','staged','original')]:
                q[n]=[a-b for a,b in zip(q[u],q[v],strict=True)]
            for pub,own in [('ideal','ideal'),('ideal_without_storage','no_deposit')]:
                q[pub]=[x[alias]['staged'][own] for x in matched]
            for name,values in q.items():
                z=stats[name]
                assert z['n']==len(values) and z['ties']==values.count(0) and z['wins']==sum(t>0 for t in values)
                for k,v in [('mean',mean(values) if values else None),('median',median(values) if values else None),('excluding_best',mean(sorted(values)[:-1]) if len(values)>1 else None)]:
                    assert (z[k] is None if v is None else abs(z[k]-v/1000000)<F('0.000000000001')),(k,v,z[k])
                    outputs['summary_cells']+=1
    return dict(outputs)

if __name__=='__main__':
    print(confirm())
