"""Reconcile every dated forecast against the independent output."""
import math,json,csv,io,sys,hashlib
from pathlib import Path
F=Path(__file__).resolve().parent
R=F.parent/'teams'/'forecast_ref'
def sha(b):return hashlib.sha256(b).hexdigest()
seen={}
def read(file,key):
    d=file.read_bytes()
    if key!=sha(d):raise ValueError(str(file.name))
    seen[file.relative_to(F.parent).as_posix()]=key
    return d
def obj(file,key):return json.loads(read(file,key))
def table(file,key):
    r=list(csv.reader(io.StringIO(read(file,key).decode('ascii'))))
    h=r.pop(0)
    assert h=='k,pair,method,open,end,mask,p0,p1,p2,p3,p4,w0,w1,w2,w3,loss,center'.split(',')
    assert len(r)==7280 and all(len(row)==len(h)for row in r)
    a={tuple(row[:3]):row for row in r}
    assert len(a)==7280
    return a
def check():
    assert sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__
    record=obj(F/'Result.json','2c919d4cedade3597728e8a3802393b4359a586618c42d700f7ab83c52ec0e25')
    s=obj(F/'Summary.json',record['summary'])
    a=table(F/'Scores.csv',record['scores'])
    r=obj(R/'Assessment.json','c9dde6841760076db2da3036620fc1efd7d2fc472853fe28656e3d85c4cf993b')
    audit=obj(R/'Audit.json','053989bdb90954a9978f06573045197009f6c24f20627cc1208fd9f0da3abae3')
    b=table(R/'Reference.csv',r['csv_sha256'])
    assert a.keys()==b.keys()and r['missing']==record['missing']==0 and s['next_practice_test']==r['proceed']==False
    gaps=[]
    def same(x,y):
        if y is None or x is None:
            assert y==x
            gaps.append(0)
        else:
            e=abs(float(x)-float(y))
            assert math.isfinite(e) and e<=1e-10,(x,y,e)
            gaps.append(e)
    for k,v in a.items():
        assert v[:6]==b[k][:6]
        for i in range(6,17):same(v[i],b[k][i])
    mx=max(gaps);t=len(gaps);assert t==80080
    assert r['strongest_group_one_based']==s['remove']
    for name,u in r['metrics'].items():
        for key,prop in [('loss','loss'),('p','predicted'),('rate','observed'),('center','center'),('sign','direction')]:
            same(u[key],s['methods'][name][prop])
        for col in ('center','all'):
            for x,y in zip(s['bins'][name][col],r['bins'][name][col],strict=True):
                for m,n in [('bin','bin'),('n','n'),('prob','mean_p'),('actual','rate')]:same(x[m],y[n])
    def delta(g,name='Plain'):
        return g[name]['loss']-g['Panel']['loss']
    for p,m in s['pairs'].items():same(delta(m),r['pairs'][p])
    for g,d in zip(s['groups'],r['groups'],strict=True):same(g['adv'],d)
    for v,u in zip(s['interval'],r['interval'],strict=True):same(v,u)
    same(s['advantage'],r['advantage'])
    checks={'lower':s['interval'][0],'first':delta(s['halves'][0]),'last':delta(s['halves'][1]),
            'strongest_removed':delta(s['removed']),'Equal':delta(s['methods'],'Equal'),
            'Local':delta(s['methods'],'Local'),'Flat_center':.25-s['methods']['Panel']['center']}
    checks.update({'without_'+p:delta(m)for p,m in s['omit'].items()})
    assert r['decision_margins'].keys()==checks.keys()
    for k,x in checks.items():same(x,r['decision_margins'][k])
    assert not all(s['checks'].values())
    doc=dict(inputs=seen,code=sha(Path(__file__).read_bytes()),rows=len(a),checked_fields=len(a)*17,extra_checks=len(gaps)-t+1,
        tolerance=1.e-10,worst_field_difference=mx,largest_difference=max(gaps),passes=False,agreed=True)
    buf=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
    p=F/'Matched.json'
    if not p.exists():
        with p.open('xb')as out:out.write(buf)
    assert p.read_bytes()==buf
    print(doc['checked_fields'],doc['extra_checks'],doc['largest_difference'],sha(buf))
if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    check()
