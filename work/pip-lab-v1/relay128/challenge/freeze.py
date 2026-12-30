"""PIP-446. Verify seven-day schedules, archived coverage and identity before pricing."""
from collections import defaultdict
from datetime import datetime, UTC
from fractions import Fraction as F
from pathlib import Path
from hashlib import sha256
import csv, json, io, sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12)
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
I = LAB / 'progress50/ideas'
BASE = I / 'round47'
FEEDS = ('kucoin','binance')
H = 3600
GAP = H * 168
START = {w:int(datetime(y,8,1,tzinfo=UTC).timestamp()) for w,y in [('full',2025),('restart',2026)]}
END = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
CLOCK = range(START['full'], END, 6*H)

def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%dT%H:%MZ')

def sha(p):
    assert p.resolve()==p and p.is_relative_to(LAB)
    return sha256(p.read_bytes()).hexdigest()

def read(p):
    with p.open(encoding='ascii',newline='') as f:
        return list(csv.DictReader(f,strict=True))

def load(p):
    return json.loads(p.read_bytes())

def pack(data):
    return (json.dumps(data,sort_keys=True,indent=2,default=str)+'\n').encode('ascii')

def emit(name,raw,create=False):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha(path)

def table(name,rows,create=False):
    stream=io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return emit(name,stream.getvalue().encode('ascii'),create)

def choices():
    assert sha(BASE/'breadth/Choices.csv')==sha(BASE/'critic/Choices.csv')=='a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7'
    c=read(BASE/'breadth/Choices.csv')
    assert len(c)==1948 and [r['decision'] for r in c]==list(map(stamp,CLOCK))
    return {f:{t:r[f] for t,r in zip(CLOCK,c,strict=True)} for f in FEEDS}

def near(goal,prior):
    shared=len(goal & prior)
    union=len(goal | prior)
    assert union and 20*shared < 19*union
    return [shared,union]

def bounds(goal,current,rows):
    # P = archived set. |P intersect goal| <= |P minus current| + |goal intersect current|.
    # All three terms on the right follow from the archived comparisons and observed choices.
    result={}
    for name,r in rows.items():
        past=r['union']-len(current)+r['shared']
        cap=min(past,len(goal),past-r['shared']+len(current & goal))
        floor=past+len(goal)-cap
        assert 0<=cap and 20*cap < 19*floor,(name,cap,floor)
        result[name]=[cap,floor]
    worst=max(result,key=lambda k:F(*result[k]))
    return dict(checked=len(rows),highest_bound=result[worst],reference=worst)

def freeze(create=False):
    pins={}
    def pin(p,expected=None):
        h=sha(p)
        if expected:
            assert h==expected,p.name
        pins[p.relative_to(LAB).as_posix()]=h
    for local in ('Plan.md','freeze.py','score.py','account/check.py','reference/check.py','lookup/Check.md','novelty/Check.md','critic/Check.md'):
        pin(HERE/local)
    pin(HERE.parent/'ideas/Plan.md')
    pin(I/'round51/recovery/archive.py','8dadf909f2db4349ee9413749559cd751107d1778402919a4d09ba314a1c9c9d')
    pin(I/'round61/retest/primary.py','71584cd4decf225a8e08fbf2cab9ec154cb0630a291a25e7d302320b8cc68b14')
    pin(I/'round61/Durations.csv','4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc')
    pin(LAB/'teams/quantity_hold/Rules.json','92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e')
    pin(BASE/'Release.json','c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c')
    pin(I/'round39/Terms.csv','4648284f7ab70befcab5b44322283910b90c69ecc1e676f15100071392bf21fd')
    pin(I/'round41/retest/New.csv','03ef3b41b9aab8bf53568abfc96bc079af85bca9ab1d919d415d0fd699665c0e')
    for p in ('breadth/Choices.csv','critic/Choices.csv','Sales.csv','retest/New.csv','Additional.json','steady/Check.json'):
        pin(BASE/p,load(BASE/'Release.json')['files'][p])
    current=choices()
    early=load(BASE/'steady/Check.json')['windows']
    extra=load(BASE/'Additional.json')['tests']
    assert len(extra)==84
    recent=defaultdict(set)
    for n in (47,49,51,55,57,59,61):
        folder=I/f'round{n}'
        pin(folder/'Reviews.csv',load(folder/'Release.json')['files']['Reviews.csv'])
        for r in read(folder/'Reviews.csv'):
            if r['micro']=='0' and r['symbol']:
                recent[r['window'],n,r['feed']].add((r['decision'],r['symbol']))
    rows=[]
    cases={}
    sequences={}
    lookup=(HERE/'lookup/Check.md').read_text(encoding='utf-8')
    for w,start in START.items():
        for f in FEEDS:
            seq={}
            for t in range(start,END,6*H):
                t0=t-GAP
                source=stamp(t0) if t0>=start else ''
                seq[t]=current[f][t0] if source else ''
                rows.append(dict(window=w,feed=f,decision=stamp(t),source=source,symbol=seq[t],
                                 current=current[f][t],unavailable=int(not source)))
            sequences[w,f]=seq
            sig=sha256(','.join(seq.values()).encode()).hexdigest()
            assert sig in lookup
            goal={(stamp(t),s) for t,s in seq.items() if s}
            base={(stamp(t),current[f][t]) for t in seq if current[f][t]}
            assert base==recent[w,47,f]==recent[w,61,f]
            assert len(goal)>0 and len(base)==early[w][f]['nominations']
            dated=early[w][f]['comparisons']
            undated={r['label']:r for r in extra if r['window']==w and r['feed']==f}
            assert (len(dated),len(undated))==(96,21)
            checks={f'round{n}/{feed}':near(goal,other) for (v,n,feed),other in recent.items() if w==v}
            assert len(checks)==14
            cases[w+'|'+f]=dict(reviews=len(seq),unavailable=28,picks=len(goal),current=len(base),
                fingerprint=sig,current_overlap=near(goal,base),recent=checks,
                archived_bounds=bounds(goal,base,dated),digest_only_bounds=bounds(goal,base,undated))
    assert len(rows)==4872
    digest=table('Schedule.csv',rows,create)
    doc=dict(study='PIP-446',rule='same-feed raw nomination D-168h within each start, 24h hold, no wrap',
             dated_lookups=35,other_indexed=21,threshold_percent=95,comparable_duplicate=False,
             inputs=pins,cases=cases,schedule=digest,first_week_basis='decision',new_market_observations=0)
    sealed=emit('Freeze.json',pack(doc),create)
    return sealed,sequences

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--seal'])
    print(freeze(bool(sys.argv[1:]))[0])
