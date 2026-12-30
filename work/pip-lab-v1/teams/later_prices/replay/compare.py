"""Post-score comparison. Reads sealed reports only. Never accesses price archives."""
from collections import Counter
import hashlib,sys,json
from datetime import UTC,datetime
from pathlib import Path

HERE=Path(__file__).resolve().parent

def sha(raw):
    return hashlib.sha256(raw).hexdigest()
def verify(ok,reason):
    if not ok: raise ValueError(reason)
def load(path):
    raw=path.read_bytes()
    return json.loads(raw),sha(raw)
def save(name,payload):
    path=HERE/name
    if not path.exists():
        with path.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=payload),fp,sort_keys=True,indent=2)
            fp.write('\n')
    previous,h=load(path)
    verify(previous['bound']==payload,'comparison changed')
    print(name,h)
def equal(a,b,path,counts):
    verify(type(a)==type(b),'type '+path)
    if isinstance(a,dict):
        verify(a.keys()==b.keys(),'keys '+path)
        for key in a: equal(a[key],b[key],path+'.'+key,counts)
    elif isinstance(a,list):
        verify(len(a)==len(b),'rows '+path)
        for i,pair in enumerate(zip(a,b,strict=True)):
            equal(*pair,f'{path}[{i}]',counts)
    else:
        verify(a==b,'mismatch '+path)
        counts[type(a).__name__]+=1
def evidence(phase,calendar_hash,result_hash):
    previous=phase=='fixture'
    prefix='Fixture' if previous else ''
    fixture,fixture_id=load(HERE/'Fixture.json')
    frozen,method=load(HERE/'Frozen.json')
    verify(fixture['sealed']['method']==method,'validation method')
    for name,h in frozen['sealed']['files'].items():
        verify(sha((HERE/name).read_bytes())==h,'source altered')
    if previous:
        bound=fixture['sealed']['outputs']
        claim=fixture_id
    else:
        receipt,claim=load(HERE/'Receipt.json')
        verify(receipt['sealed']['validation']==fixture_id and receipt['sealed']['method']==method,'release chain')
        bound=receipt['sealed']['results']
    report={}
    for file,lead_hash in [('Calendar.json',calendar_hash),('Results.json',result_hash)]:
        name=prefix+file
        ours,our_digest=load(HERE/name)
        verify(bound[name]==our_digest,'changed independent file')
        other,other_digest=load(HERE.parent/name)
        verify(other_digest==lead_hash,'changed lead file')
        c=Counter()
        equal(ours,other,file,c)
        report[name]=dict(scalars=sum(c.values()),types=dict(c),lead=other_digest,review=our_digest)
        if file=='Calendar.json':
            report[name].update(reviews=len(ours['reviews']),events=len(ours['events']))
        else:
            report[name].update(accounts=len(ours),months=sum(len(v['monthly']) for v in ours.values()),
                                changes=sum(len(v['changes']) for v in ours.values()))
    print(report)
    save(prefix+'Agreement.json',dict(driver=sha(Path(__file__).read_bytes()),
                                      independent=claim,files=report))
if __name__=='__main__':
    verify(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
           sys.dont_write_bytecode,'use Python 3.12 -I -S -B')
    verify(len(sys.argv)==4 and sys.argv[1] in ('fixture','extension'),'supply phase, lead calendar SHA and results SHA')
    evidence(*sys.argv[1:])
