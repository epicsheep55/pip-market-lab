"""Compare archive receipts to the response record and independently count accepted hours."""
import collections,csv,hashlib,json,sys,time
from pathlib import Path
from datetime import datetime,timezone,timedelta
D=Path(__file__).resolve().parent
LAB=D.parent
LOCK='fe1b3d96ac7c472764ff0aa9ac752424e25b060524966cc743fa626252fa38b8'
DL='ae0b5ff30fcfe112a017f9969e35d0f13534c08ee339039589bde4b0ec64ca62'
META='8221a28fdad1668dcc70d9b2326688741012ef1373939f75c15c2884f2767c86'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p,key):
    assert p==p.resolve()and p.is_relative_to(LAB)and sha(p)==key,p.name
    return json.loads(p.read_bytes())
def verify():
    assert sys.version_info[:2]==(3,12)and __debug__
    design=read(D/'Source-design.json',LOCK)
    src=design['data']
    log=read(D/'Downloads.json',DL)
    meta=read(D/'Prepared.json',META)
    assert src['code']==meta['code']and design['at']<log['start']<log['end']
    assert meta['source']==log['pin']==LOCK and meta['downloads']==DL
    assert all(sha(D/name)==v for name,v in src['sources'].items())
    assert sha(LAB/'teams/extension_transfer/plan.json')==src['plan']
    assert sha(LAB/'teams/extension_transfer/code.json')==src['code']
    order=sorted(sum(src['groups'].values(),[]))
    assert len(set(order))==14 and len(src['dates'])==35
    slots=[(item['month'],item['symbol'])for item in log['files']]
    assert len(slots)==log['count']==490 and slots==[(m,t)for m in src['dates']for t in order]
    calls=log['trail']
    assert all(z['attempt']==1 and z['code']in (200,404)and log['start']<=z['at']<=z['end']<=log['end']for z in calls)
    assert calls[0]['gap_us']is None and all(z['gap_us']>=1_650_000 and z['at']>=prev['end']for prev,z in zip(calls,calls[1:]))
    jj=iter(calls)
    missing=collections.Counter()
    old=collections.Counter()
    expect=collections.Counter()
    for x in log['files']:
        name=x['symbol']+'-1h-'+x['month']+'.zip'
        d=D/'archive'
        assert json.loads((d/(name+'.json')).read_bytes())==x
        if x['folder']=='new':
            assert name not in src['found']
            a=next(jj)
            assert a['name']==name+'.CHECKSUM'
            if x['status']=='missing':
                assert x['http']==a['code']==404 and x['missing']=='checksum'
                assert not (d/name).exists()and not(d/(name+'.CHECKSUM')).exists()
                missing[x['symbol']]+=1
                continue
            b=next(jj)
            assert a['code']==b['code']==200 and b['name']==name
            assert a['sha']==sha(d/a['name'])==x['info']['proof_sha256']and b['sha']==sha(d/name)==x['info']['sha256']
            assert b['length']==x['info']['zip_bytes']
        else:
            q=src['found'][name]
            assert q['folder']==x['folder'] and q['sha256']==x['info']['sha256']and q['proof']==x['info']['proof_sha256']
            old[q['folder']]+=1
        assert x['status']=='verified'
        expect[x['symbol'],x['month']]+=x['info']['usable']
    assert next(jj,None)is None
    cnt=collections.Counter()
    groups={}
    for g,v in meta['groups'].items():
        path=D/(g+'.csv')
        assert path.stat().st_size==v['length'] and sha(path)==v['sha256']
        last=('',0);n=0
        with path.open(newline='',encoding='ascii')as f:
            inp=csv.reader(f)
            assert next(inp)==['symbol','utc','open','high','low','close']
            for name,second,op,hi,lo,cl in inp:
                t=int(second)
                assert (name,t)>last and name in src['groups'][g]and not t%3600
                a,b,c,d=map(float,(lo,op,cl,hi))
                assert 0<a<=min(b,c)<=max(b,c)<=d<float('inf')
                last=(name,t);n+=1
                cnt[name,datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m')]+=1
        assert n==sum(x['active']for x in v['coverage'].values())
        groups[g]=dict(usable=n,hours=sum(x['hours']for x in v['coverage'].values()))
    assert cnt==expect and sum(old.values())==len(src['found'])==139
    return dict(verified=490-sum(missing.values()),missing=dict(missing),reused=dict(old),responses=len(calls),
        minimum_gap_us=min(x['gap_us']for x in calls[1:]),groups=groups,source=LOCK,downloads=DL,prepared=META,
        method=sha(Path(__file__)))
def main():
    doc=verify()
    out=(json.dumps(doc,indent=2,sort_keys=True)+'\n').encode()
    f=D/'Operator.json'
    if sys.argv[1:]==['record']and not f.exists():
        with f.open('xb')as t:t.write(out)
    assert f.read_bytes()==out
    print(sha(f),doc['verified'],doc['groups'])
if __name__=='__main__':main()
