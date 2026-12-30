"""PIP-395. Inventory of existing daily records. No account or price calculation."""
import hashlib
import json
import runpy
import sys
from collections import Counter
from datetime import datetime as dt
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = 'ideas/round47/'
TEAM = 'ideas/round49/'
PLAN = '68289a073abb1065217747c723ab54a8500fc94c6bea2ccb46e45f31c2918e64'
RELEASE = 'c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
program = OLD+'recovery/inventory.py'
seal = 'e5d942b9011b0beda310c42784e894e7b3f2e142c9332e78ff97d3600755ba15'
assert hashlib.sha256((ROOT/program).read_bytes()).hexdigest()==seal
old = runpy.run_path(str(ROOT/program))
read,rows,pins,key = (old[n] for n in ('read','rows','PINS','key'))
L,R,U,H,FEEDS,FEES,CAP=(old[n] for n in ('L','R','U','H','FEEDS','FEES','CAP'))


def manifests():
    read(TEAM+'Plan.md',PLAN)
    read(program,seal)
    files,counts=old['manifest']()
    f=files[47]=json.loads(read(OLD+'Release.json',RELEASE))['files']
    assert f['recovery/inventory.py']==seal
    agreement=json.loads(read(OLD+'Agreement.json',f['Agreement.json']))
    receipt=json.loads(read(OLD+'retest/Receipt.json',f['retest/Receipt.json']))
    assert f['retest/Receipt.json']==agreement['primary']
    assert agreement['new_hash']==receipt['new_hash']==f['retest/New.csv']
    assert f['recovery/Gaps.csv']==receipt['inventory']
    assert f['recovery/Supplement.csv']==receipt['supplement']
    assert receipt['opportunities']==agreement['opportunities']=='058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e'
    assert receipt['new_keys']==agreement['newly_priced']==344
    assert receipt['full_cap_gaps']==518
    counts[47]=receipt['new_keys']
    return files,counts


def synthetic():
    checks=old['synthetic']()
    # One valid last decision and four following appointments without a daily horizon.
    stamp=old['stamp']
    dates=[dict(decision=stamp(U-i*6*H),kucoin='BTC',binance='ETH') for i in range(5,0,-1)]
    chosen,late=old['expand'](dates,U-30*H,U)
    assert len(chosen)==4 and len(late)==16
    assert {k[2] for k in chosen}=={stamp(U-30*H)}
    assert chosen.isdisjoint(late)
    return dict(**checks,boundary_kept=len(chosen),boundary_late=len(late))


def prior(files,chosen):
    layer,status,all39,refs,small,former=old['prior'](files,chosen)
    assert not small and len(status)==30972
    f=files[47]
    gaps=set()
    for r in rows(OLD+'recovery/Gaps.csv',f['recovery/Gaps.csv']):
        k=key(r)
        assert D(r['cap'])==CAP and k not in status and k not in gaps and k not in refs
        gaps.add(k)
    assert len(gaps)==518
    new,small=old['merge_daily'](status,gaps,rows(OLD+'retest/New.csv',f['retest/New.csv']),
                                  former['old']['times'])
    assert not small and len(new)==344 and len(status)==31316
    layer['R47_added']=chosen&new
    prior41=set(refs)
    prior47=set()
    for r in rows(OLD+'recovery/Supplement.csv',f['recovery/Supplement.csv']):
        k=key(r)
        assert k not in status and k not in prior47 and k not in gaps and D(r['cap'])==CAP
        item=(r['source'],int(r['line']),r['status'])
        assert refs.setdefault(k,item)==item
        prior47.add(k)
    assert len(prior47)==28 and len(prior41&prior47)==1 and len(refs)==51
    assert set.union(*layer.values())==chosen&status.keys()
    return layer,status,all39,refs,former,prior41,prior47


def calendar(receipt,choices):
    b=TEAM+'breadth/'
    proof=json.loads(read(b+'Receipt.json',receipt))
    freeze=json.loads(read(b+'Freeze.json',proof['freeze']))
    assert freeze['plan']==PLAN and proof['files']['Choices.csv']==choices
    source=rows(b+'Choices.csv',choices)
    assert source.fieldnames==['decision',*FEEDS]
    return old['expand'](source,L,U)


def emit(name,text,save):
    path=HERE/name
    data=text.encode('utf8')
    if save and not path.exists():
        with path.open('xb') as dest:
            dest.write(data)
    if path.exists():
        assert data==path.read_bytes(), name
    print(name,hashlib.sha256(data).hexdigest())


def inspect(files,counts,save):
    layer,status,_,refs,_,p41,p47=prior(files,set())
    assert not set.union(*layer.values())
    pre=dict(inputs=pins,synthetic=synthetic(),new_keys=counts,
             prior_csv={str(n):v['retest/New.csv']for n,v in files.items()},
             base_keys=len(status),supplements=dict(round41=len(p41),round47=len(p47),
             common=len(p41&p47),distinct=len(refs)))
    emit('Preflight.json',json.dumps(pre,indent=2,sort_keys=True)+'\n',save)
    print('verified daily keys',len(status),'distinct earlier references',len(refs))


def dated(files,receipt,choices,save):
    chosen,late=calendar(receipt,choices)
    layer,status,all39,refs,former,p41,p47=prior(files,chosen)
    archived=set(status)
    extra=old['extras'](chosen,status,refs,former)
    assert set(extra)==status.keys()-archived and set(extra)<=chosen
    assert chosen&refs.keys()<=extra.keys()
    layer['added_sales']={k for k,v in extra.items() if v[2]=='ok'}
    layer['added_refusals']=extra.keys()-layer['added_sales']
    known=chosen&status.keys()
    gaps=chosen-known
    assert sum(map(len,layer.values()))==len(known) and set.union(*layer.values())==known
    records=[]
    for window,start in [('full',L),('restart',R)]:
        for f in FEEDS:
            for m in FEES:
                scope={k for k in chosen|late if k[:2]==(f,m) and dt.fromisoformat(k[2])>=start}
                records.append((window,f,m,len(scope&chosen),len(scope&late),len(scope&all39),
                                *(len(scope&group) for group in layer.values()),len(scope&known),len(scope&gaps)))
    table=former['table']
    text=table('window feed micro in_horizon late R39_all '+' '.join(layer)+' known gaps',records)
    print(text,'keys',len(chosen),'prior',len(known),'gaps',len(gaps),'R41 supplements',len(chosen&p41),
          'R47 supplements',len(chosen&p47),'both',len(chosen&p41&p47))
    print('additional',dict(Counter((v[0],v[2])for v in extra.values())))
    emit('Gaps.csv',table('feed micro decision symbol cap',((*k,'0.62')for k in sorted(gaps))),save)
    emit('Supplement.csv',table('feed micro decision symbol cap source line status',
         ((*k,'0.62',*extra[k])for k in sorted(extra))),save)
    emit('Coverage.csv',text,save)
    emit('Pins.json',json.dumps(pins,indent=2,sort_keys=True)+'\n',save)


if __name__=='__main__':
    args=sys.argv[1:]
    save=args[-1:]==['--save']
    if save:
        args=args[:-1]
    files,counts=manifests()
    if not args:
        inspect(files,counts,save)
    elif len(args)==3 and args[0]=='released':
        dated(files,args[1],args[2],save)
    else:
        raise SystemExit('Default preflight or released RECEIPT CHOICES [--save]')
