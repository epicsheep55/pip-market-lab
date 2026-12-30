"""Compare the independent A reproduction against the named release, without using its implementation."""
from exit_independent import F,run,verified,D,LOCK
import hashlib,json
from statistics import mean,median
from collections import Counter
OUR='8b2f0e00780f7c00465cb01010ce20735fd235610df398f4b20872270e0651b4'
THEIR='a12265cd3c03e6edfa89184f1aca8d8daca6aa8ed00a48c444d16407df17fca2'
def confirm():
    data=run()
    packet=(json.dumps(data,sort_keys=True,default=str,indent=2)+'\n').encode()
    assert hashlib.sha256(packet).hexdigest()==OUR
    assert (D/'Exit-A-check.json').read_bytes()==packet
    published=verified(D.parent/'architecture'/'exit_lab'/'exits-a.json',THEIR)
    assert published['through']=='a' and published['lock']==LOCK
    outputs=Counter()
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
    for section in published['summary']:
        series=data[key(section)]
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
