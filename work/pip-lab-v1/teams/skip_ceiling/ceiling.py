"""PIP-187. Optimistic arithmetic only. Never create replacement starts or resize an order."""
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
WEEK=HERE.parent/'week_reference'
PINS={'Seal.json':'f374941cf43120300ff2a1ef62e0e4eb18b91772de8708a5f4a3fd19abdd569b',
      'Calendar.json':'a24b09bf190a5b6a1695110e847ebc449f1a695945dae4fc85e4ed1596cce735',
      'Screen.json':'b71350adcbe47608de97e83bd1e5528b653ce77a156a04762469ef97adbed654',
      'review/Agreement.json':'e7dc780fc872b957b8eeae32feeed7e90784a1dd3b4d9c4871f388ceefd16073'}


def confirm(test,label):
    if not test:
        raise ValueError('PIP-187 '+label)


def sha(raw):
    return sha256(raw).hexdigest()


def read(path,pin):
    raw=path.read_bytes()
    confirm(sha(raw)==pin,'input digest '+path.name)
    return raw


def record(name,obj):
    raw=(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')
    target=HERE/name
    if not target.exists():
        with target.open('xb') as f:
            f.write(raw)
    confirm(target.read_bytes()==raw,'changed output '+name)
    return sha(raw)


def prior():
    proof=json.loads(read(WEEK/'Seal.json',PINS['Seal.json']))['method']
    for f in ('ledger.py','archive.py'):
        read(WEEK/f,proof['sources'][f])
    return proof['inputs']


prior()
sys.path.insert(0,str(WEEK))
import archive
import ledger
confirm(Path(archive.__file__)==WEEK/'archive.py' and Path(ledger.__file__)==WEEK/'ledger.py','verified modules')


def design():
    files=('Plan.md','Schema.md','ceiling.py','cases.py')
    sources=prior()
    calendar=json.loads(read(WEEK/'Calendar.json',PINS['Calendar.json']))
    match=json.loads(read(WEEK/'review/Agreement.json',PINS['review/Agreement.json']))
    confirm(calendar['screen']==PINS['Screen.json']==match['bound']['compared']['Screen.json']['independent']
            and calendar['seal']==PINS['Seal.json'],'previous matching calendar')
    read(WEEK/'Screen.json',PINS['Screen.json'])
    return dict(study='PIP-187',previous=PINS,bindings={k:v for k,v in sources.items()
                if k.startswith('run01/') or k=='protocol.json' or k.startswith('inputs/') and not k.endswith('jsonl')},
                files={k:sha((HERE/k).read_bytes()) for k in files})


def verify(seal):
    spec=json.loads(read(HERE/'Seal.json',seal))
    confirm(spec['method']==design(),'precommitted calculation')


def bound(changes,minimum=100):
    confirm(type(minimum) is int and minimum>0 and all(type(x) is int for x in changes),'amounts')
    n=len(changes)
    ranked=sorted(changes,reverse=True)
    prefix=list(accumulate(ranked,initial=0))
    positive=sum(x>0 for x in changes)
    flat=changes.count(0)
    capacity=max((i for i,total in enumerate(prefix) if total>0),default=0)
    fewest=n-capacity if capacity else None
    count=max(positive,minimum) if n>=minimum else None
    result=dict(all_net=prefix[-1],wins=positive,flat=flat,losses=n-positive-flat,
                count_shortfall=max(0,minimum-n),maximum_profitable_count=capacity,
                minimum_losses_removed=fewest,minimum_removed_at_100=fewest if capacity>=minimum else None,
                profitable_count_shortfall=max(0,minimum-capacity),best_count=count,
                best_net=None,strict_shortfall=None,best_gain=None,without_best=None,remaining_count=None)
    if count is not None:
        best=prefix[count]
        gain=max(0,ranked[0])
        confirm((best>0)==(capacity>=minimum) and best==max(prefix[minimum:]),'bound')
        result.update(best_net=best,strict_shortfall=max(0,1-best),best_gain=gain,
                      without_best=best-gain,remaining_count=count-int(gain>0))
    if capacity:
        confirm(prefix[capacity]>0 and (capacity==n or prefix[capacity+1]<=0),'minimum exclusions')
        confirm(all(z<0 for z in ranked[capacity:]),'remove losses only')
    return result


def calendar(rows):
    closed=[z for z in rows if z[3] in ('stop','time')]
    gaps=[(i,z[0]) for i,z in enumerate(rows) if z[3] in ('canceled','unresolved')]
    confirm(len(closed)+len(gaps)==len(rows),'event type')
    confirm(all(z[5] is None and z[6] is None for z in rows if z[3] in ('canceled','unresolved')),'unknown amounts')
    confirm(all(type(z[5]) is int and type(z[6]) is int and z[5]>=z[6] for z in closed),'charges')
    return dict(status='UNRESOLVED' if gaps else 'COMPLETE',scheduled=len(rows),closed=len(closed),
                canceled=sum(z[3]=='canceled' for z in rows),unresolved=sum(z[3]=='unresolved' for z in rows),
                prefix=gaps[0][0] if gaps else len(rows),first_gap=gaps[0][1] if gaps else None,rows=rows,
                standard=None if gaps else bound([z[5] for z in closed]),
                higher=None if gaps else bound([z[6] for z in closed]))


def price(seal):
    archive.environment()
    verify(seal)
    bindings=prior()
    originals=archive.histories(bindings)
    schedule=json.loads(read(WEEK/'Screen.json',PINS['Screen.json']))
    confirm(len(schedule)==48 and set(schedule)==set(originals),'calendar set')
    accounts={}
    for group in archive.REF:
        market=archive.Market(bindings,group,False)
        for key,standard in originals.items():
            if group!=standard['group']:
                continue
            src=schedule[key]
            priced,_=ledger.original(market,src,standard,*archive.window(group,standard['phase']))
            rows=[]
            for d,name,ticket,status,_ignored,reason,at,raw in priced:
                confirm(d<at and (raw is None)==(status!='closed'),'settlement')
                # PIP-185 rise flags have no role in this bound.
                x=ledger.change(ticket,raw,'standard') if raw is not None else None
                y=ledger.change(ticket,raw,'stress') if raw is not None else None
                rows.append([d,name,ticket,reason,at,x,y])
            account=calendar(rows)
            for k in ('scheduled','closed','canceled','unresolved'):
                confirm(account[k]==src[k],'frozen count')
            if account['status']=='COMPLETE':
                confirm(account['standard']['all_net']==standard['net'],'booked standard')
                confirm(account['standard']['maximum_profitable_count']>=
                        account['higher']['maximum_profitable_count'],'weak dominance')
            accounts[key]=account
        del market
    verify(seal)
    results=record('Bounds.json',accounts)
    receipt=record('Receipt.json',dict(seal=seal,results=results,windows=len(accounts),
                          known=sum(z['closed'] for z in accounts.values()),
                          complete=sum(z['status']=='COMPLETE' for z in accounts.values())))
    print('Bounds',results,'Receipt',receipt)


if __name__=='__main__':
    confirm(len(sys.argv)==2,'release with seal')
    price(sys.argv[1])
