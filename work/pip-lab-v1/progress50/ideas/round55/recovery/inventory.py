"""PIP-409. Inventory only. Do not price an order or run an account."""
import hashlib
import json
import runpy
import sys
from collections import Counter
from datetime import datetime as dt
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
OLD='ideas/round49/'
BASE='ideas/round55/'
PLAN='9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52'
RELEASE='8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282'
program=OLD+'recovery/inventory.py'
digest='d405348b7b5c45d461813f11797524abc96bec32896578200896c156f154afff'
assert hashlib.sha256((ROOT/program).read_bytes()).hexdigest()==digest
previous=runpy.run_path(str(ROOT/program))
read,rows,pins,key,old=(previous[n]for n in ('read','rows','pins','key','old'))
L,R,U,H,FEEDS,FEES,CAP=(previous[n]for n in ('L','R','U','H','FEEDS','FEES','CAP'))


def manifest():
    plan=read(BASE+'Plan.md',PLAN).decode('utf8')
    assert 'D+1h' in plan and 'D+25h' in plan and 'never PIP-403 delayed fills' in plan
    read(program,digest)
    files,counts=previous['manifests']()
    f=files[49]=json.loads(read(OLD+'Release.json',RELEASE))['files']
    assert f['recovery/inventory.py']==digest
    a=json.loads(read(OLD+'Agreement.json',f['Agreement.json']))
    p=json.loads(read(OLD+'retest/Receipt.json',f['retest/Receipt.json']))
    assert a['primary']==f['retest/Receipt.json']
    assert p['inventory']==f['recovery/Gaps.csv'] and p['supplement']==f['recovery/Supplement.csv']
    assert p['prior_keys']==31316 and p['full_cap_gaps']==30
    assert p['new_hash']==a['new_hash']==f['retest/New.csv']
    assert p['new_keys']==a['newly_priced']==18
    counts[49]=p['new_keys']
    # Check later methods solely for comparability. Never open the delayed ledgers.
    delayed=json.loads(read('ideas/round51/Release.json','9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119'))['files']
    terms=read('ideas/round51/Plan.md',delayed['Plan.md']).decode('utf8')
    assert 'D+2h' in terms and 'D+26h' in terms and 51 not in files
    for name,pin in {
        'costs/round51/Plan.md':'6bca55c2cb78468c4c575bae52c0a6dcc0660228e04026e16ddb0472a963362e',
        'robustness/round51/Scope.md':'8551bedcc8d85490d9b3ca3e743f35fcdab53cb4e83ac4e4698fb5b72a7435b6',
        'robustness/round53/Scope.md':'ba99f24e42c2d802111adfedc3d51be8f9e85d198a93090412a81010d8fbce4f',
        'evidence/round52/Freeze.md':'5d7bdb78ff41d1285ad5bdd971e1fa0775ba5f48015ee3bc6369682ce4a2b5be',
        'execution/round51/Contract.md':'6344a08fdb07252d203fb9acfc868d73c612474e333631ddba7ff686366437da',
    }.items():
        read(name,pin)
    return files,counts


def prior(files,chosen):
    layer,status,r39,refs,former,p41,p47=previous['prior'](files,chosen)
    assert len(status)==31316
    r49=files[49]
    gaps=set()
    for r in rows(OLD+'recovery/Gaps.csv',r49['recovery/Gaps.csv']):
        k=key(r)
        assert k not in status and k not in refs and k not in gaps and D(r['cap'])==CAP
        gaps.add(k)
    assert len(gaps)==30
    assert not list(rows(OLD+'recovery/Supplement.csv',r49['recovery/Supplement.csv']))
    new,small=old['merge_daily'](status,gaps,rows(OLD+'retest/New.csv',r49['retest/New.csv']),former['old']['times'])
    assert not small and len(new)==18 and len(status)==31334
    layer['R49_added']=chosen&new
    assert set.union(*layer.values())==chosen&status.keys()
    return layer,status,r39,refs,former,p41,p47


def emit(name,content,save):
    p=HERE/name
    data=content.encode('utf8')
    if save and not p.exists():
        with p.open('xb')as out:
            out.write(data)
    if p.exists():
        assert p.read_bytes()==data,name
    print(name,hashlib.sha256(data).hexdigest())


def prepare(files,counts,save):
    _,status,_,refs,_,p41,p47=prior(files,set())
    report=dict(inputs=pins,synthetic=previous['synthetic'](),new_keys=counts,
                prior_csv={str(n):f['retest/New.csv'] for n,f in files.items()},
                base_keys=len(status),supplements=dict(round41=len(p41),round47=len(p47),round49=0,
                common=len(p41&p47),distinct=len(refs)),delayed_terms_used=0)
    assert not any(p.endswith('New.csv') and '/round51/' in p for p in pins)
    emit('Preflight.json',json.dumps(report,indent=2,sort_keys=True)+'\n',save)
    print('daily records',len(status),'distinct prior supplementary references',len(refs))


def calendar(receipt,choices):
    b=BASE+'breadth/'
    proof=json.loads(read(b+'Receipt.json',receipt))
    freeze=json.loads(read(b+'Freeze.json',proof['freeze']))
    assert freeze['plan']==PLAN and proof['files']['Choices.csv']==choices
    source=rows(b+'Choices.csv',choices)
    assert source.fieldnames==['decision',*FEEDS]
    chosen,late=old['expand'](source,L,U)
    ranks=rows(b+'Ranks.csv',proof['files']['Ranks.csv'])
    seen=set()
    expected={(f,d):s for f,m,d,s in chosen|late if m=='0'}
    for r in ranks:
        k=r['feed'],r['decision']
        assert k not in seen and r['winner']==expected.get(k,'')
        seen.add(k)
    assert seen=={(f,old['stamp'](L+i*6*H))for f in FEEDS for i in range((U-L)//(6*H))}
    return chosen,late


def dated(files,receipt,choices,save):
    chosen,late=calendar(receipt,choices)
    layer,status,r39,refs,former,p41,p47=prior(files,chosen)
    original=set(status)
    extra=old['extras'](chosen,status,refs,former)
    assert set(extra)==status.keys()-original and set(extra)<=chosen
    assert chosen&refs.keys()<=extra.keys()
    layer['added_sales']={k for k,r in extra.items()if r[2]=='ok'}
    layer['added_refusals']=extra.keys()-layer['added_sales']
    known=chosen&status.keys()
    gaps=chosen-known
    assert sum(map(len,layer.values()))==len(known) and set.union(*layer.values())==known
    report=[]
    for window,start in [('full',L),('restart',R)]:
        for f in FEEDS:
            for m in FEES:
                scope={k for k in chosen|late if k[:2]==(f,m) and dt.fromisoformat(k[2])>=start}
                report.append((window,f,m,len(scope&chosen),len(scope&late),len(scope&r39),
                               *(len(scope&group) for group in layer.values()),len(scope&known),len(scope&gaps)))
    table=former['table']
    coverage=table('window feed micro in_horizon late R39_all '+' '.join(layer)+' known gaps',report)
    print(coverage,'keys',len(chosen),'known',len(known),'gaps',len(gaps),
          'prior references',len(chosen&p41),len(chosen&p47),len(chosen&p41&p47))
    print('supplement',dict(Counter((v[0],v[2]) for v in extra.values())))
    emit('Gaps.csv',table('feed micro decision symbol cap',((*k,'0.62')for k in sorted(gaps))),save)
    emit('Supplement.csv',table('feed micro decision symbol cap source line status',
         ((*k,'0.62',*extra[k])for k in sorted(extra))),save)
    emit('Coverage.csv',coverage,save)
    emit('Pins.json',json.dumps(pins,indent=2,sort_keys=True)+'\n',save)


if __name__=='__main__':
    args=sys.argv[1:]
    save=args[-1:]==['--save']
    if save:
        args=args[:-1]
    files,counts=manifest()
    if not args:
        prepare(files,counts,save)
    elif len(args)==3 and args[0]=='released':
        dated(files,args[1],args[2],save)
    else:
        raise SystemExit('Default preflight or released RECEIPT CHOICES [--save]')
