"""Compare all independent results and the lead's published tables after both scores exist."""
from collections import Counter
from datetime import UTC,datetime
from pathlib import Path
import csv,hashlib,json,sys

HERE=Path(__file__).resolve().parent

def ensure(condition,msg):
    if not condition: raise ValueError(msg)
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def get(path,digest=None):
    raw=path.read_bytes()
    if digest:
        ensure(hashlib.sha256(raw).hexdigest()==digest,'digest '+path.name)
    return json.loads(raw)
def save(name,details):
    target=HERE/name
    if not target.exists():
        with target.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=details),fp,sort_keys=True,indent=2)
            fp.write('\n')
    ensure(get(target)['bound']==details,'retained evidence change')
    print(sha(target),details)

def exact(ours,theirs,path,counts):
    ensure(type(ours)==type(theirs),'type '+path)
    if isinstance(ours,dict):
        ensure(ours.keys()==theirs.keys(),'keys '+path)
        for key in ours:
            exact(ours[key],theirs[key],path+'.'+key,counts)
    elif isinstance(ours,list):
        ensure(len(ours)==len(theirs),'count '+path)
        for i,item in enumerate(ours): exact(item,theirs[i],path+f'[{i}]',counts)
    else:
        ensure(ours==theirs,'value '+path)
        counts[type(ours).__name__]+=1

def csv_check(ours):
    tables={}
    for file in ('Accounts.csv','Monthly.csv'):
        path=HERE.parent/file
        columns=['case','rate','horizon' if file=='Accounts.csv' else 'month']
        assumed={}
        for key,account in ours.items():
            name,rate=key.split('|')
            if file=='Accounts.csv':
                for horizon in ('year','full'):
                    assumed[name,rate,horizon]=dict(case=name,rate=rate,horizon=horizon,**account[horizon])
            else:
                for record in account['monthly']:
                    assumed[name,rate,record['month']]=dict(case=name,rate=rate,**record)
        cells=0
        available=len(assumed)
        with path.open('r',encoding='utf-8-sig',newline='') as fp:
            for row in csv.DictReader(fp):
                ident=tuple(row[k] for k in columns)
                ensure(ident in assumed,'unexpected record '+str(ident))
                original=assumed.pop(ident)
                ensure(row.keys()==original.keys(),'table fields '+file)
                for k,v in original.items():
                    ensure(row[k]==('' if v is None else str(v)),f'{ident} {k}')
                    cells+=1
        ensure(not assumed,'missing table rows')
        tables[file]=dict(sha=sha(path),rows=available,cells=cells)
    return tables

def main():
    ensure(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated,
           'isolated Python 3.12')
    ensure(len(sys.argv)==3 and sys.argv[1] in ('paths','tables'),'mode, lead Paths.json SHA')
    first=HERE/'Receipt.json'
    proof=get(first)['sealed']
    frozen=get(HERE/'Frozen.json',proof['method'])['sealed']
    for name,identity in frozen['files'].items():
        ensure(sha(HERE/name)==identity,'independent code changed')
    ours=get(HERE/'Paths.json',proof['paths'])
    theirs=get(HERE.parent/'Paths.json',sys.argv[2])
    folder=Counter()
    exact(ours,theirs,'Paths',folder)
    wrapped=dict(lead=sys.argv[2],review=proof['paths'],proof=sha(first),method=sha(Path(__file__)),
                 values=dict(folder),total=sum(folder.values()),accounts=len(ours),
                 trades=sum(len(a['trades']) for a in ours.values()),
                 months=sum(len(a['monthly']) for a in ours.values()))
    save('Agreement.json',wrapped)
    if sys.argv[1]=='tables':
        save('Table-check.json',dict(agreement=sha(HERE/'Agreement.json'),tables=csv_check(ours)))

if __name__=='__main__':
    main()
