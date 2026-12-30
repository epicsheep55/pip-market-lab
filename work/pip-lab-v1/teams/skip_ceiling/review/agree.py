"""Compare independent and lead artifacts only after both are sealed."""
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
import hashlib,json,sys

HERE=Path(__file__).resolve().parent

def check(ok,where):
    if not ok:
        raise ValueError(where)

def read(p):
    raw=p.read_bytes()
    return json.loads(raw),hashlib.sha256(raw).hexdigest()

def compare(d1,d2,label,c):
    check(type(d1)==type(d2),'type '+label)
    if isinstance(d1,dict):
        check(d1.keys()==d2.keys(),'keys '+label)
        for k in d1:
            compare(d1[k],d2[k],label+'.'+k,c)
    elif isinstance(d1,list):
        check(len(d1)==len(d2),'length '+label)
        for j,v in enumerate(d1):
            compare(v,d2[j],f'{label}[{j}]',c)
    else:
        check(d1==d2,'amount '+label)
        c[type(d1).__name__]+=1

def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
          sys.dont_write_bytecode,'isolated Python 3.12 required')
    frozen,fid=read(HERE/'Frozen.json')
    checked,cid=read(HERE/'Result-check.json')
    own,oid=read(HERE/'Bounds.json')
    check(checked['bound']['seal']==fid and checked['bound']['result']==oid and len(own)==48,'chain')
    for name,sha in frozen['bound']['files'].items():
        check(hashlib.sha256((HERE/name).read_bytes()).hexdigest()==sha,'changed '+name)
    lead,lid=read(HERE.parent/'Bounds.json')
    counts=Counter()
    compare(own,lead,'root',counts)
    summary={}
    for phase in ('validation','later'):
        selected=[z for k,z in own.items() if k.endswith('|'+phase)]
        ready=[z for z in selected if z['status']=='COMPLETE']
        eligible=[z for z in ready if z['closed']>=100]
        totals={}
        for label in ('standard','higher'):
            possible=[z[label]['best_net'] for z in eligible]
            totals[label]=dict(positive=sum(a>0 for a in possible),
                               tie=sum(a==0 for a in possible),negative=sum(a<0 for a in possible),
                               still_positive=sum(z[label]['without_best']>0 for z in eligible))
        summary[phase]=dict(complete=len(ready),fewer_than_100=len(ready)-len(eligible),
                            unknown=len(selected)-len(ready),eligible=len(eligible),rates=totals)
    target=HERE/'Agreement.json'
    value=dict(sources=cid,driver=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),lead=lid,
               independent=oid,scalars=dict(counts),summary=summary)
    if not target.exists():
        with target.open('x',encoding='ascii',newline='\n') as f:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=value),f,sort_keys=True,indent=2)
            f.write('\n')
    evidence,eid=read(target)
    check(evidence['bound']==value,'agreement changed')
    print(eid,value)

if __name__=='__main__':
    main()
