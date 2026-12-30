"""Offline, invented cases only. The public reader is disabled during these tests."""
from pathlib import Path
import sys,runpy,json
from copy import deepcopy
F=Path(__file__).resolve().parent
u=runpy.run_path(str(F/'capture.py'))
assert u['pins']()['program']=='70b92ac85726f83d9cda423a48154a91165d354498a62dd3b12c9ef08f01446e'
a,f=u['setup']()
def off(*_):raise AssertionError('unexpected call')
a['f'].disarmed=a['f'].public_lines=off
example=json.loads((F.parents[1]/'evidence/round49/syntheticExample.json').read_bytes())
assert example['fictional']
v=example['model']['rows'][0]
def fake(j,market,principal):
    when=u['START']+45+j*60
    return dict(v,asset=2*market-1,pool=market*2,at=when,cycle=j+1,i=j,principal=principal,
        migration_at=when-2,threshold=(19*principal+19)//20+2*v['fee'])
def study():
    stamps=[(1,50),(2,50),(3,50),(2,50),(1,75),(2,75),(3,82),(1,82),(1,50),(2,50),(4,75)]
    stamps.extend([(4,75)]*(30-len(stamps)))
    return [fake(j,k,p*10000)for j,(k,p)in enumerate(stamps)]
def judge(rows):return u['evaluate'](rows,a,f)
rows=study()
z=judge(rows)
assert z['first'] is None and z['exact50']['rows']==6 and z['exact50']['markets']==3
assert z['missing']==1 and z['pairs'][0]['between']==[4,7] and z['pairs'][1]['between']==[]
assert z['pairs'][0]['second']==8 and z['pairs'][1]['second']==3
assert all(z['types'][k]['time_only']==1 for k in ('switch','direct'))
assert z['types']['switch']['intermediate']==2 and not z['types']['direct']['intermediate']
# A later return cannot replace the first, even if unlike it.
q=deepcopy(rows)
q[9].update(rug=True)
r=judge(q)
assert r['pairs']==z['pairs']and r['exact50']['preliminary']==1
q[8].update(rug=True)
r=judge(q)
assert r['pairs'][0]['changed']==['rug']
assert r['types']['switch']['transitions']['preliminary']=={'up':1,'down':0}
q[0].update(rug=True)
q[8].update(rug=False)
r=judge(q)
assert r['types']['switch']['transitions']['preliminary']=={'up':0,'down':1}
t=u['compare'](rows[10:],a['d'].verified)
assert not t['pairs']and not t['switched_observed']and t['missing']==0
q=deepcopy(rows)
q[3]['migration_at']=q[1]['migration_at']
assert judge(q)['pairs'][1]['changed']==['verified']
q=deepcopy(rows)
q[3]['migration_at']=q[3]['at']-90
assert judge(q)['types']['direct']['time_only']==1
bad=0
for field,val in [('cycle',0),('at',u['END']),('asset',2),('extra',True),('veto',False),('principal',-1)]:
    q=deepcopy(rows)
    q[3][field]=val
    try:judge(q)
    except (AssertionError,ValueError,TypeError):bad+=1
    else:raise AssertionError(field)
for k in u['FIELDS'][1:]:
    q=deepcopy(rows)
    q[8][k]=not q[8][k] if type(q[8][k])is bool else 'test'
    r=u['compare'](q,a['d'].verified)
    assert r['pairs'][0]['changed']==[k] and r['types']['switch']['changes']==1
print('PASS direct, different amounts, missing, repeats, rollover, freshness,',bad,'rejections and',len(u['FIELDS']),'comparison fields')
