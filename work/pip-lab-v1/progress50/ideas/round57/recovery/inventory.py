"""PIP-419. Verify recorded D+1 appointments and identify gaps. No account replay."""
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
BASE='ideas/round57/'
PRIOR='ideas/round55/'
PLAN='f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139'
RELEASE='4624f644c5a0966e07a5b8e88250743af36d4f34956dd994546eb35e2c8305e6'
program=PRIOR+'recovery/inventory.py'
seal='5a970fd9249676ee68fdbe0e830558b427dc04ca942c06f24563437a9b2ffd07'
assert hashlib.sha256((ROOT/program).read_bytes()).hexdigest()==seal
prev=runpy.run_path(str(ROOT/program))
read,rows,pins,key,old=(prev[n]for n in ('read','rows','pins','key','old'))
L,R,U,H,FEEDS,FEES,CAP=(prev[n]for n in ('L','R','U','H','FEEDS','FEES','CAP'))


def manifest():
    plan=read(BASE+'Plan.md',PLAN).decode('utf8')
    assert 'D+1h' in plan and 'D+25h' in plan and 'never PIP-403 delayed fills' in plan
    read(program,seal)
    files,counts=prev['manifest']()
    f=files[55]=json.loads(read(PRIOR+'Release.json',RELEASE))['files']
    assert f['recovery/inventory.py']==seal and 51 not in files
    a=json.loads(read(PRIOR+'Agreement.json',f['Agreement.json']))
    p=json.loads(read(PRIOR+'retest/Receipt.json',f['retest/Receipt.json']))
    assert p['plan']==f['Plan.md'] and a['primary']==f['retest/Receipt.json']
    assert p['inventory']==f['recovery/Gaps.csv'] and p['supplement']==f['recovery/Supplement.csv']
    assert p['prior_keys']==31363 and p['full_cap_gaps']==368
    assert p['new_hash']==a['new_hash']==f['retest/New.csv']
    assert p['new_keys']==a['newly_priced']==226
    counts[55]=p['new_keys']
    return files,counts


def existing(files,chosen):
    layer,status,r39,refs,former,p41,p47=prev['prior'](files,chosen)
    assert len(status)==31334 and len(refs)==51
    f=files[55]
    gaps=set()
    for r in rows(PRIOR+'recovery/Gaps.csv',f['recovery/Gaps.csv']):
        k=key(r)
        assert k not in status and k not in refs and k not in gaps and D(r['cap'])==CAP
        gaps.add(k)
    assert len(gaps)==368
    new,small=old['merge_daily'](status,gaps,rows(PRIOR+'retest/New.csv',f['retest/New.csv']),former['old']['times'])
    assert not small and len(new)==226 and len(status)==31560
    layer['R55_added']=chosen&new
    p55=set()
    for r in rows(PRIOR+'recovery/Supplement.csv',f['recovery/Supplement.csv']):
        k=key(r)
        assert k not in status and k not in p55 and k not in gaps and D(r['cap'])==CAP
        v=r['source'],int(r['line']),r['status']
        assert refs.setdefault(k,v)==v
        p55.add(k)
    assert len(p55)==29 and len(p55&(p41|p47))==5 and len(refs)==75
    assert set.union(*layer.values())==chosen&status.keys()
    assert not any(p.startswith('ideas/round51/') and p.endswith('.csv') for p in pins)
    return layer,status,r39,refs,former,p47


def original_gaps(files):
    # R57 cannot nominate any symbol beyond the R47 list. A separate subtraction
    # from its original gaps must hence reproduce the full stock intersection.
    name='recovery/Gaps.csv'
    left={key(r)for r in rows('ideas/round47/'+name,files[47][name])if D(r['cap'])==CAP}
    assert len(left)==518
    used={}
    for n in (47,49,55):
        file='retest/New.csv'
        fresh={key(r)for r in rows('ideas/round'+str(n)+'/'+file,files[n][file])if D(r['cap'])==CAP}
        used[n]=left&fresh
        left-=fresh
    assert [len(v) for v in used.values()]==[344,10,6] and len(left)==158
    return left,used


def calendar(files,receipt,choices):
    b=BASE+'breadth/'
    proof=json.loads(read(b+'Receipt.json',receipt))
    freeze=json.loads(read(b+'Freeze.json',proof['freeze']))
    assert freeze['plan']==PLAN and proof['files']['Choices.csv']==choices
    source=rows(b+'Choices.csv',choices)
    assert source.fieldnames==['decision',*FEEDS]
    chosen,late=old['expand'](source,L,U)
    name='breadth/Choices.csv'
    candidates={(feed,r['decision']):r[feed] for r in rows('ideas/round47/'+name,files[47][name])for feed in FEEDS}
    assert len(candidates)==3896
    winners={(f,t):s for f,m,t,s in chosen|late if m=='0'}
    ranks=rows(b+'Ranks.csv',proof['files']['Ranks.csv'])
    assert ranks.fieldnames=='feed decision candidate base extra winner'.split()
    seen=set()
    for r in ranks:
        k=r['feed'],r['decision']
        assert k not in seen and r['candidate']==candidates[k]
        kept=r['candidate'] if r['base']==r['extra']=='pass' else ''
        assert kept==r['winner']==winners.get(k,'')
        seen.add(k)
    assert seen==candidates.keys()
    return chosen,late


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
    _,stock,_,refs,_,_=existing(files,set())
    residual,used=original_gaps(files)
    assert residual.isdisjoint(stock) and residual.isdisjoint(refs)
    report=dict(inputs=pins,synthetic=prev['previous']['synthetic'](),new_keys=counts,
                prior_csv={str(n):v['retest/New.csv']for n,v in files.items()},
                base_keys=len(stock),supplements=dict(round41=24,round47=28,round49=0,round55=29,
                common=6,distinct=len(refs)),delayed_terms_used=0,
                original_gaps=dict(initial=518,matched={str(n):len(v) for n,v in used.items()},remaining=len(residual)))
    emit('Preflight.json',json.dumps(report,indent=2,sort_keys=True)+'\n',save)
    print('base',len(stock),'distinct supplemental references',len(refs),'maximum gaps',len(residual))


def dated(files,receipt,choices,save):
    chosen,late=calendar(files,receipt,choices)
    layer,status,r39,refs,former,p47=existing(files,chosen)
    prior=set(status)
    extra=old['extras'](chosen,status,refs,former)
    assert set(extra)==status.keys()-prior==chosen&p47
    layer['added_sales']={k for k,r in extra.items()if r[2]=='ok'}
    layer['added_refusals']=extra.keys()-layer['added_sales']
    known=chosen&status.keys()
    gaps=chosen-known
    assert sum(map(len,layer.values()))==len(known) and set.union(*layer.values())==known
    residual,used=original_gaps(files)
    assert chosen&residual==gaps
    for n,group in used.items():
        assert chosen&group==layer['R'+str(n)+'_added']
    report=[]
    for window,start in [('full',L),('restart',R)]:
        for f in FEEDS:
            for m in FEES:
                scope={k for k in chosen|late if k[:2]==(f,m) and dt.fromisoformat(k[2])>=start}
                report.append((window,f,m,len(scope&chosen),len(scope&late),len(scope&r39),
                               *(len(scope&group) for group in layer.values()),len(scope&known),len(scope&gaps)))
    table=former['table']
    coverage=table('window feed micro in_horizon late R39_all '+' '.join(layer)+' known gaps',report)
    print(coverage,'keys',len(chosen),'known',len(known),'gaps',len(gaps))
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
