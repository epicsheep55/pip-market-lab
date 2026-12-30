"""Gate PIP-470 on archived PIP-440 rows without calling its pricing code."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction as Q
from collections import defaultdict
from datetime import datetime, UTC
from itertools import product
import csv,io,json,runpy,sys

assert __debug__ and sys.version_info[:2]==(3,12)
assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
OLD=LAB/'relay128/ideas'
IDEAS=HERE.parent/'ideas'
WINDOWS={'full':'2025-08-01T00:00Z','restart':'2026-08-01T00:00Z'}
FEEDS=('kucoin','binance')
END='2026-12-01T00:00Z'
PINS={
    IDEAS/'Freeze.md':'5e3e9ff4d4101f399a9dff42fe4b3e207af060de2f8c2d4e3bf186177a78deb8',
    IDEAS/'residual/Novelty.json':'8a3909c042576166d29a5f6e7325132489887dfd403766a871551b61def398d0',
    OLD/'Result.json':'9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974',
    LAB/'teams/quantity_hold/Rules.json':'92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e',
}
def digest(p):
    assert p.resolve()==p and p.is_relative_to(LAB)
    return sha256(p.read_bytes()).hexdigest()

def stamp(t):
    return datetime.fromtimestamp(t*3600,UTC).strftime('%Y-%m-%dT%H:%MZ')

def hour(s):
    t=int(datetime.fromisoformat(s).timestamp())//3600
    assert stamp(t)==s
    return t

def read(p):
    with p.open(encoding='ascii',newline='') as f:
        return list(csv.DictReader(f,strict=True))

def load(p):
    return json.loads(p.read_bytes())

def pinned(files):
    for p,pin in files.items():
        assert digest(p)==pin,p.name
    return {p.relative_to(LAB).as_posix():h for p,h in files.items()}

def save(name,data,create=False):
    payload=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(payload)
    assert path.read_bytes()==payload,name
    return digest(path)

def read_tape(paths):
    tape={}
    for p in paths:
        for r in read(p):
            k=r['feed'],r['symbol'],hour(r['hour'])
            assert k not in tape and k[0] in FEEDS
            v={s:Q(r[s]) for s in ('open','low','close')}
            assert 0<v['low']<=min(v['open'],v['close'])
            tape[k]=v
    return tape

def demand(seq,f):
    return {(f,s,k) for t,(s,h) in seq.items() if s and t+1+h<hour(END)
            for k in (t-1,*range(t+1,t+2+h))}

def prepared():
    inputs=pinned(PINS)
    assert load(IDEAS/'residual/Novelty.json')['unmatched_in_checked_records']=={'KB':4,'BK':4}
    released=load(OLD/'Result.json')['files']
    inputs.update(pinned({OLD/name:released[name] for name in ('critic/Hours.csv','breadth/Schedule.csv','Sales.csv','Reviews.csv','Accounts.csv')}))
    engine=runpy.run_path(str(HERE/'replay.py'))['account']
    rules=load(LAB/'teams/quantity_hold/Rules.json')
    sequences={s:{} for s in FEEDS}
    for r in read(OLD/'breadth/Schedule.csv'):
        t=hour(r['decision'])
        seq=sequences[r['feed']]
        assert t not in seq and r['symbol'] in ('',*rules)
        seq[t]=r['symbol'],int(r['hours'] or '0')
    assert all(list(seq)==list(range(hour(WINDOWS['full']),hour(END),6)) for seq in sequences.values())
    return inputs,engine,sequences,rules

def group(path,crossed=False):
    out=defaultdict(list)
    for r in read(path):
        keys=('window','signal','execution','micro') if crossed else ('window','feed','micro')
        out[tuple(r[k] for k in keys)].append(r)
    return out

def check_transactions(reviews,sales,reference,actual,crossed=False):
    for ours,theirs in zip(reviews,reference,strict=True):
        assert (stamp(ours['decision']),ours['symbol'],ours['status'])==(theirs['decision'],theirs['symbol'],theirs['status']),theirs
        if crossed:
            assert int(theirs['hours'] or '0')==ours['hours']
    for ours,theirs in zip(sales,actual,strict=True):
        for k in ('decision','entry','exit'):
            assert stamp(ours[k])==theirs[k],(theirs['decision'],k)
        for k in ('symbol','reason'):
            assert ours[k]==theirs[k]
        for k in ('units','buy','sell','debit','credit','net','gross','settled','cap'):
            assert ours[k]==Q(theirs[k]),(theirs['decision'],k)
        if crossed:
            assert int(theirs['hours'])==ours['hours']

def diagonal(create=False):
    inputs,engine,series,rules=prepared()
    ref=runpy.run_path(str(HERE/'reference/check.py'))['verify']()
    expected={(r['window'],r['feed'],r['micro']):r for r in ref}
    tape=read_tape([OLD/'critic/Hours.csv'])
    needed=set().union(*(demand(series[f],f) for f in FEEDS))
    assert tape.keys()==needed and len(needed)==32018
    logs=group(OLD/'Reviews.csv')
    trades=group(OLD/'Sales.csv')
    totals=group(OLD/'Accounts.csv')
    assert len(expected)==8 and expected.keys()==logs.keys()==trades.keys()==totals.keys()
    footprint=[]
    outcomes={}
    for w,f,m in product(WINDOWS,FEEDS,('0','200')):
        k=w,f,m
        out,rev,sales=engine(hour(WINDOWS[w]),hour(END),f,f,int(m),series[f],tape,rules)
        assert out['cash'] is not None and out['missing']==out['unresolved']==out['outstanding_debit']==0
        check_transactions(rev,sales,logs[k],trades[k])
        for col in 'reviews blank busy late close open sales stops h24 h72 cash net gross cost missing unresolved outstanding_debit'.split():
            assert out[col]==Q(expected[k]['opening' if col=='open' else col]),(k,col)
        acct,=totals[k]
        for col in 'cash no_best no_asset remaining_cash'.split():
            assert out[col]==Q(acct[col]),(k,col)
        assert out['top']==acct['top']
        assert sum(s['debit'] for s in sales)==Q(expected[k]['debit'])
        footprint.append(dict(window=w,feed=f,micro=m,reviews=len(rev),sales=len(sales),stops=out['stops'],
                              h24=out['h24'],h72=out['h72'],cash=acct['cash']))
        outcomes[w,f,f,m]=out
    for p in ('replay.py','diagonal.py','Method.md','reference/check.py'):
        inputs[(HERE/p).relative_to(LAB).as_posix()]=digest(HERE/p)
    doc=dict(study='PIP-470',phase='original',matched=footprint,inputs=inputs,unique_hours=len(tape),
        reviews=sum(r['reviews'] for r in footprint),sales=sum(r['sales'] for r in footprint),
        stops=sum(r['stops'] for r in footprint),missing=0,unresolved=0,fresh_sales=0)
    assert (doc['reviews'],doc['sales'],doc['stops'])==(9744,564,20)
    return save('Diagonals.json',doc,create),outcomes

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--seal'])
    print(diagonal(bool(sys.argv[1:]))[0])
