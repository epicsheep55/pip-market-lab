"""Team records are checked against the director's exact receipts before publication."""
from pathlib import Path
import hashlib,json,sys
D=Path(__file__).resolve().parent
W=D/'verified-handoffs'
TEAM=set('execution engineering signals critics product creatives edge research'.split())
GAPS={82:{'product'},84:{'product'},86:{'product'},88:{'product','edge'},94:{'product','edge'}}
def need(ok):
    if not ok:raise ValueError('directory evidence missing or inconsistent')
def read(f):
    need(f.resolve()==f and f.is_file()and f.stat().st_size<3000000)
    return f.read_bytes()
def batch_kind(a,last):
    return 'certified' if a>=100 and last>=119 else 'handoff' if a>=56 else 'mobilization'
def batch_name(a,last):
    return f'{batch_kind(a,last)}-r{a}-{a+1}.json'
def row(root,first,last):
    raw=read(root/batch_name(first,last))
    d=json.loads(raw)
    names=set(d['teams']);missing=TEAM-names;totals=d['counts']
    need(names<=TEAM and len(names)==totals['lead_reports']>0 and totals['roster']==119)
    if missing:need(d.get('note','').strip())
    counts={f'r{i}':0 for i in (first,first+1)}
    for name,team in d['teams'].items():
        need(team['lead']=='/root/research_director/'+name)
        need(set(team['per_round'])==set(counts))
        for k,n in team['per_round'].items():
            need(type(n)is int and 0<=n<=(14 if name=='research'else 15))
            need(sum(k in rec for rec in team['receipts'].values())==n)
            counts[k]+=n
    need(counts==totals['per_round'] and sum(counts.values())==totals['completed'])
    return dict(start=first,missing=sorted(missing),hash=hashlib.sha256(raw).hexdigest(),n=counts)
def missing_for(root,last,write=False):
    need(type(last)is int and last%2==1 and 25<=last<=9999)
    need(root.resolve()==root==D.parents[1]/'director'and W.resolve()==W)
    if write:W.mkdir(exist_ok=True)
    missing=GAPS.copy()
    vetted=last>=119
    for i in range(100 if vetted else 104,last,2):
        data=row(root,i,last)
        path=W/(('certified-' if vetted else '')+str(i)+'.json')
        encoded=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode('ascii')
        if write and not path.exists():
            with path.open('xb')as f:f.write(encoded)
            print(i,data['n'],','.join(data['missing']),data['hash'][:12])
        need(read(path)==encoded)
        if data['missing']:missing[i]=set(data['missing'])
    return missing
if __name__=='__main__':
    need(len(sys.argv)==3 and sys.argv[1]=='record')
    missing_for(D.parents[1]/'director',int(sys.argv[2]),True)
