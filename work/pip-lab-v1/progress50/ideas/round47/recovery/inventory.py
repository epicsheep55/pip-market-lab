"""PIP-388. Default mode opens pinned prior manifests only. No funded replay."""
import csv
import hashlib
import io
import json
import runpy
import sys
from collections import Counter
from datetime import datetime as dt, timedelta as td
from decimal import Decimal as D, getcontext
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
getcontext().prec = 50
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H = td(hours=1)
L,R,U = (dt.fromisoformat(t+'T00:00Z') for t in ('2025-08-01','2026-08-01','2026-12-01'))
FEEDS,FEES = ('kucoin','binance'),('0','200')
NAMES = {'BNB','BTC','ETH','SOL','TAO','XRP','ZEC'}
CAP = D('0.62')
PINS = {}
RELEASES = {
    37:'5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca',
    39:'e2b8ff4c5e097651a740486fb8cd4e8eaf33b7b4462f53b409b01c2c4f791834',
    41:'49aa0544fc879b16d20231013eb15657630a85c3f84495aa5b9faa0c237fc907',
    43:'575cc2cd671556c51829d3a5f717ead492600ec01ebe097c9664cee97279a3dc',
}


def read(file,sha):
    data = (ROOT/file).read_bytes()
    assert hashlib.sha256(data).hexdigest()==sha==PINS.setdefault(file,sha),file
    return data


def rows(file,sha):
    return csv.DictReader(io.StringIO(read(file,sha).decode('utf8')),strict=True)


def manifest():
    files,counts = {},{}
    for n,seal in RELEASES.items():
        pre = 'ideas/round'+str(n)+'/'
        f = files[n] = json.loads(read(pre+'Release.json',seal))['files']
        agreement = json.loads(read(pre+'Agreement.json',f['Agreement.json']))
        receipt = json.loads(read(pre+'retest/Receipt.json',f['retest/Receipt.json']))
        assert f['retest/Receipt.json']==agreement['primary']
        assert receipt['opportunities']=='058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e'
        counts[n]=receipt['new_keys']
        assert counts[n]==agreement['newly_sized' if n==43 else 'newly_priced']
        if n==39:
            assert receipt['size']==24920 and receipt['files']['Terms.csv']==f['Terms.csv']
        else:
            assert receipt['new_hash']==f['retest/New.csv']
        if n==41:
            assert receipt['inventory']==f['recovery/Gaps.csv']
            assert receipt['supplement']==f['recovery/Supplement.csv']
            assert agreement['new_hash']==receipt['new_hash']
    assert counts=={37:1031,39:16983,41:894,43:0}
    return files,counts


def stamp(t):
    return t.strftime('%Y-%m-%dT%H:%MZ')


def key(r):
    return tuple(r[n] for n in ('feed','micro','decision','symbol'))


def expand(records,start,end):
    chosen,late = set(),set()
    for i,r in zip(range((end-start)//(6*H)),records,strict=True):
        d = start+i*6*H
        assert r['decision']==stamp(d)
        for f in FEEDS:
            if r[f]=='':
                continue
            assert r[f] in NAMES
            for m in FEES:
                k = f,m,r['decision'],r[f]
                assert k not in chosen and k not in late
                (chosen if d+25*H<end else late).add(k)
    return chosen,late


def register(target,k,status):
    assert status in ('ok','open','close')
    assert target.setdefault(k,status)==status,k


def merge_daily(status,gaps,records,times):
    new,seen,small = set(),set(),set()
    for r in records:
        k,cap = key(r),D(r['cap'])
        assert k[0] in FEEDS and k[1] in FEES and k[3] in NAMES
        assert k+(cap,) not in seen and 0<cap<=CAP
        seen.add(k+(cap,))
        assert r['status'] in ('ok','open','close')
        if r['status']=='ok':
            times(r)
        else:
            assert not any(r.get(n) for n in 'entry exit reason units buy sell debit credit net gross'.split())
        if cap<CAP:
            small.add(k+(cap,))
            continue
        assert k in gaps and k not in status
        register(status,k,r['status'])
        new.add(k)
    return new,small


def synthetic():
    t = dt.fromisoformat('2001-01-01T00:00Z')
    data = [dict(decision=stamp(t+i*6*H),kucoin=s,binance='') for i,s in enumerate(('BTC','','SOL','ETH','ETH','BTC'))]
    data[0]['binance']='BTC'
    chosen,late=expand(data,t,t+36*H)
    assert len(chosen)==4 and len(late)==8 and not chosen&late
    k = 'kucoin','0',stamp(t),'BTC'
    assert k in chosen and ('binance',*k[1:]) in chosen
    def fail(f):
        try:
            f()
        except (AssertionError,ValueError):
            return
        raise AssertionError('negative fixture accepted')
    fail(lambda:expand(data[:-1],t,t+36*H))
    fail(lambda:expand(data[::-1],t,t+36*H))
    fail(lambda:expand([data[0]|dict(kucoin='OTHER'),*data[1:]],t,t+36*H))
    record=dict(zip('feed micro decision symbol'.split(),k))|dict(cap='0.62',status='close')
    other=record|dict(cap='0.61',status='open')
    status={}
    full,small=merge_daily(status,chosen,[other,record],None)
    assert full=={k} and small=={k+(D('.61'),)} and status=={k:'close'}
    register(status,k,'close')
    fail(lambda:register(status,k,'open'))
    fail(lambda:merge_daily({},chosen,[record,record],None))
    fail(lambda:merge_daily({},chosen,[record|dict(cap='0.63')],None))
    fail(lambda:merge_daily({},chosen,[record|dict(micro='310')],None))
    fail(lambda:merge_daily({},chosen,[record|dict(feed='unknown')],None))
    fail(lambda:merge_daily({},chosen,[record|dict(exit=stamp(t+25*H))],None))
    fail(lambda:merge_daily({},set(),[record],None))
    fail(lambda:merge_daily({},chosen,[record|dict(status='missing')],None))
    return dict(chosen=len(chosen),late=len(late),lower_cap_excluded=len(small),negative_fixtures=11)


def calendar(plan,receipt,choices):
    pre='ideas/round47/'
    read(pre+'Plan.md',plan)
    b=pre+'breadth/'
    proof=json.loads(read(b+'Receipt.json',receipt))
    freeze=json.loads(read(b+'Freeze.json',proof['freeze']))
    assert freeze['plan']==plan and proof['files']['Choices.csv']==choices
    source=rows(b+'Choices.csv',choices)
    assert source.fieldnames==['decision',*FEEDS]
    return expand(source,L,U)


def prior(files,chosen):
    b='ideas/round41/'
    manifest=files[41]
    code='recovery/inventory.py'
    read(b+code,manifest[code])
    former=runpy.run_path(str(ROOT/b/code))
    layers,status,r39=former['archive'](chosen)
    for path,pin in former['pins'].items():
        assert PINS.setdefault(path,pin)==pin
    assert len(status)==30078
    gaps=set()
    for r in rows(b+'recovery/Gaps.csv',manifest['recovery/Gaps.csv']):
        k=key(r)
        assert D(r['cap'])==CAP and k not in gaps and k not in status
        gaps.add(k)
    assert len(gaps)==1096
    new,small=merge_daily(status,gaps,rows(b+'retest/New.csv',manifest['retest/New.csv']),former['old']['times'])
    assert len(new)+len(small)==894
    assert not list(rows('ideas/round43/retest/New.csv',files[43]['retest/New.csv']))
    layers['R41_added']=chosen&new
    references={}
    for r in rows(b+'recovery/Supplement.csv',manifest['recovery/Supplement.csv']):
        k=key(r)
        assert D(r['cap'])==CAP and k not in status and k not in references
        references[k]=(r['source'],int(r['line']),r['status'])
    assert len(references)==24
    return layers,status,r39,references,small,former


def extras(chosen,status,references,former):
    # R15 uses longer holding periods. Only its prior-close refusals can be identical.
    start_keys={k for k in chosen if k[0]=='kucoin' and k[2] in (stamp(L),stamp(R))}
    other=former['supplements'](chosen-start_keys,status)
    for path,pin in former['pins'].items():
        assert PINS.setdefault(path,pin)==pin
    if start_keys:
        start_supplement(start_keys,status,other)
    for k in chosen&references.keys():
        assert other[k]==references[k]
    return other


def start_supplement(starts,status,other):
    # The two opening hours were outside the R41 calendar. Check their archive separately.
    for file in ('Sales.csv','affordable/Sales.csv','support/Sales.csv'):
        for r in rows(file,PINS[file]):
            k='kucoin',r['micro'],r['decision'],r['symbol']
            if r.get('period')!='early' and k in starts and D(r['settled'])-D(r['net'])>=D('6.2'):
                assert status.get(k)=='ok', ('unmatched opening purchase',file,k)
    file='../teams/quantity_hold/Reviews.csv'
    for line,r in enumerate(rows(file,PINS[file]),2):
        k='kucoin','0',r['decision_utc'],r['symbol']
        if k in starts and r['case'].endswith('/10/lot') and r['stage'] in ('close','open') and D(r['cap'])==CAP:
            if k not in status:
                other[k]=file,line,r['stage']
            register(status,k,r['stage'])
    file='ideas/round15/Results.csv'
    assert PINS[file]=='dca7786c47993693f57ad4f5b24cb7649fa26910fa89e375277901adbf102961'
    proof=json.loads(read('ideas/round15/Agreement.json',PINS['ideas/round15/Agreement.json']))
    read('ideas/round15/Plan.md',proof['plan'])
    assert proof['results']==PINS[file]
    for line,r in enumerate(rows(file,PINS[file]),2):
        k='kucoin',r['micro'],r['decision'],r['symbol']
        if k not in starts or r['period']=='early' or r['mode']!='stop' or r['status']!='unavailable':
            continue
        assert r['prior_ok']=='0' and r['prior_failed']
        if k not in status:
            other[k]=file,line,'close'
        register(status,k,'close')


def emit(name,text,save):
    data=text.encode('utf8')
    target=HERE/name
    if save and not target.exists():
        with target.open('xb') as f:
            f.write(data)
    if target.exists():
        assert target.read_bytes()==data
    print(name,hashlib.sha256(data).hexdigest())


def dated(files,digests,save):
    chosen,late=calendar(*digests)
    layers,status,r39,references,small,former=prior(files,chosen)
    covered=set(status)
    extra=extras(chosen,status,references,former)
    assert set(extra)==status.keys()-covered and set(extra)<=chosen
    layers['added_sales']={k for k,v in extra.items() if v[2]=='ok'}
    layers['added_refusals']=extra.keys()-layers['added_sales']
    known=chosen&status.keys()
    gaps=chosen-known
    assert sum(map(len,layers.values()))==len(known) and set.union(*layers.values())==known
    summary=[]
    for w,start in [('full',L),('restart',R)]:
        for f in FEEDS:
            for m in FEES:
                scope={k for k in chosen|late if k[:2]==(f,m) and dt.fromisoformat(k[2])>=start}
                summary.append((w,f,m,len(scope&chosen),len(scope&late),len(scope&r39),
                     *(len(scope&g) for g in layers.values()),len(scope&known),len(scope&gaps)))
    table=former['table']
    text=table('window feed micro in_horizon late R39_all '+' '.join(layers)+' known gaps',summary)
    print(text,'keys',len(chosen),'prior',len(known),'gaps',len(gaps),'smaller R41 caps',len(small))
    print('additional',dict(Counter(v[0]for v in extra.values())),'previous R41 references',len(extra.keys()&references.keys()))
    emit('Gaps.csv',table('feed micro decision symbol cap',((*k,'0.62') for k in sorted(gaps))),save)
    emit('Supplement.csv',table('feed micro decision symbol cap source line status',
         ((*k,'0.62',*extra[k]) for k in sorted(extra))),save)
    emit('Coverage.csv',text,save)
    emit('Pins.json',json.dumps(PINS,indent=2,sort_keys=True)+'\n',save)


if __name__=='__main__':
    args=sys.argv[1:]
    save=args[-1:]==['--save']
    if save:
        args=args[:-1]
    files,counts=manifest()
    pre=dict(inputs=PINS,synthetic=synthetic(),new_keys=counts,
             prior_csv={str(n):v['retest/New.csv']for n,v in files.items()})
    if not args:
        text=json.dumps(pre,indent=2,sort_keys=True)+'\n'
        print(text)
        emit('Preflight.json',text,save)
    elif len(args)==4 and args[0]=='released':
        dated(files,args[1:],save)
    else:
        raise SystemExit('Default manifest and synthetic tests. After clearance use released PLAN RECEIPT CHOICES [--save]')
