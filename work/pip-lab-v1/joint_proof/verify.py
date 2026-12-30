"""Validate two sealed studies using independent count bounds. No sample access or network."""
from pathlib import Path
import hashlib,json,runpy,sys
if sys.version_info[:2]!=(3,12) or not __debug__:raise RuntimeError('Use CPython 3.12 without -O')
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
PINS={'edge':'4ea97698754fd7d98238aee48c5e62c4cb8519c07323b824503089798b257b61','aligned':'e1c6131dd5602b857339dc136786911ddfb0dac0c3d921aa9eddb2bd3b143f3c'}
CHECK={'edge':'d18e3d4645148bedc04194304a08c4e256f974f0f5a183b8c5f40bd3137187dc',
       'aligned':'bebc0f3d43814eb540120a007db5cee712a7b09a907954450fee588a1da55941'}
def blob(p):
    assert p.resolve()==p and p.is_relative_to(LAB) and p.is_file() and p.stat().st_size<2000000,p.name
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def unique(pairs):
    assert len(pairs)==len(dict(pairs))
    return dict(pairs)
def read(p,h):
    b=blob(p)
    assert sha(b)==h,p.name
    return json.loads(b,object_pairs_hook=unique,parse_constant=reject)
def reject(v):raise ValueError(v)
def oracle(s):
    d=read(LAB/s/'Design.json',PINS[s])
    for key,h in d['spec' if s=='aligned' else 'design']['files'].items():
        assert sha(blob(LAB/s/key))==h
    p=LAB/'teams'/(s+'_audit')/'bounds.py'
    assert sha(blob(p))==CHECK[s]
    return runpy.run_path(str(p))
def verify(pins,totals):
    a,b=(oracle(s)for s in PINS)
    n=len(pins)
    assert 0<=n<=10
    assert bool(totals)==(n in [5,10])
    q=[];t=[]
    for i,(x,y)in enumerate(pins):
        original=read(LAB/'edge'/f'block-{i}.json',x)
        aligned=read(LAB/'aligned'/f'block-{i}.json',y)
        assert original['pin']==PINS['edge'] and original['block']==i
        assert aligned['pin']==PINS['aligned'] and aligned['key']==i and aligned['parent']==x
        q.append(original['summary']);t.append(aligned['counts'])
        assert a['verify'](q[-1],i) and b['verify'](t[-1],q[-1])
    if totals:
        first=read(LAB/'edge'/f'Summary-{n}.json',totals[0])
        second=read(LAB/'aligned'/f'Summary-{n}.json',totals[1])
        group_a=[a['half'](q[i:i+5])for i in range(0,n,5)]
        group_b=[b['half'](t[i:i+5])for i in range(0,n,5)]
        yes=[r['all_met']for r in group_a]
        check=n==10 and all(yes) and all(r['passed']for g in group_b for r in g.values())
        assert first==dict(pin=PINS['edge'],inputs=[i[0]for i in pins],halves=group_a,complete=n==10)
        assert second==dict(pin=PINS['aligned'],hashes=[i[1]for i in pins],halves=group_b,original=yes,possible_follow_up=check)
        print('all summary fields reproduced',check)
    if not n:return
    obj=dict(designs=PINS,checks=CHECK,inputs=pins,summaries=totals,tool=sha(blob(Path(__file__).resolve())),counts_checked=n)
    data=(json.dumps(obj,indent=2,sort_keys=True)+'\n').encode()
    p=HERE/f'Matched-{n}.json'
    if not p.exists():
        with p.open('xb')as f:f.write(data)
    assert blob(p)==data
    print('matched',n,sha(data))
    s=q[-1]['strong'];pairs=t[-1]['paired']['primary']
    print('new strong starts',s['starts'],'priced',s['primary']['priced'],'same time pairs',pairs['aligned'],'won',pairs['won'])
if __name__=='__main__':
    hashes=[x.split('/')for x in sys.argv[1:]]
    assert all(len(h)==2 for h in hashes)
    totals=hashes.pop()if len(hashes)in [6,11] and sys.argv[-1].startswith('totals=')else []
    if totals:totals[0]=totals[0].removeprefix('totals=')
    verify(hashes,totals)
