"""Exact semantic comparison after both teams have independently scored."""
from datetime import datetime, UTC
import hashlib
import json
from pathlib import Path
import sys
from collections import Counter
HERE=Path(__file__).resolve().parent
def require(ok,why):
    if not ok:
        raise ValueError(why)

def content(path):
    raw=path.read_bytes()
    return json.loads(raw),hashlib.sha256(raw).hexdigest()

def same(a,b,label,count):
    require(type(a)==type(b),'type mismatch '+label)
    if isinstance(a,dict):
        require(a.keys()==b.keys(),'keys '+label)
        for k,v in a.items():
            same(v,b[k],label+'.'+k,count)
    elif isinstance(a,list):
        require(len(a)==len(b),'length '+label)
        for i,v in enumerate(a):
            same(v,b[i],f'{label}[{i}]',count)
    else:
        require(a==b,'value mismatch '+label)
        count[type(a).__name__]+=1

def match():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode,'isolated Python 3.12 needed')
    require(len(sys.argv)==3,'Specify lead Screen.json and Results.json')
    frozen,frozen_sha=content(HERE/'Frozen.json')
    before,before_sha=content(HERE/'Before.json')
    after,after_sha=content(HERE/'After.json')
    ensure=before['bound']
    require(ensure['freeze']==frozen_sha and after['bound']['before']==before_sha,'receipt chain')
    for path,sha in frozen['bound']['files'].items():
        require(hashlib.sha256((HERE/path).read_bytes()).hexdigest()==sha,'review source')
    verify={'Screen.json':ensure['schedule'],'Results.json':after['bound']['results']}
    receipts={}
    for (name,expected),source in zip(verify.items(),sys.argv[1:],strict=True):
        lead=Path(source).resolve()
        require(lead.is_relative_to(HERE.parent) and not lead.is_relative_to(HERE),'independent path')
        one,h=content(HERE/name)
        two,b=content(lead)
        require(h==expected and len(one)==48,'review output '+name)
        count=Counter()
        same(one,two,name,count)
        receipts[name]=dict(independent=h,lead=b,objects=len(one),scalars=dict(count))
    output=HERE/'Agreement.json'
    payload=dict(compared=receipts,after=after_sha,driver=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if not output.exists():
        with output.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=payload),fp,indent=2,sort_keys=True)
            fp.write('\n')
    result,sha=content(output)
    require(result['bound']==payload,'agreement changed')
    print(sha,receipts)
if __name__=='__main__':
    match()
