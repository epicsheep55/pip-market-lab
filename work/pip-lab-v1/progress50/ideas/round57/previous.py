"""Recover the 21 later leave-one-out references using only closes and checked methods."""
import csv
from datetime import datetime,UTC
from hashlib import sha256
import json
from math import isfinite,sqrt
from pathlib import Path
import runpy
from statistics import fmean
import sys

assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
P=ROOT/'progress50'
pins={}


def read(path,expected):
    assert path.resolve()==path and path.is_relative_to(ROOT)
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==expected,path.name
    pins[path.relative_to(ROOT).as_posix()]=expected
    return raw


def features(x):
    # Original binary64 arithmetic. Validate all 2,056 observations per history
    # against immutable full-list signatures before slicing either study window.
    a=x[-1]
    delta=[x[i]-x[i-1] for i in range(-14,0)]
    norm=sum(abs(m) for m in delta)
    rsi=sum(max(m,0) for m in delta)/norm if norm else .5
    ma=fmean(x[-24:])
    sigma=sqrt(fmean((z-ma)**2 for z in x[-24:]))
    return a/x[-7]-1,a/x[-25]-1,rsi,(a-ma)/sigma if sigma else 0.


def run():
    read(ROOT/'teams/quantity_hold/replay.py','361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4')
    archive=json.loads(read(P/'leaveout/Receipt.json','b6c5d7dd72ed057a6ca3e0969885be7db2c065b8831b7b8d4d836db4af57b2aa'))
    checks=json.loads(read(P/'leaveout/Sealed.json',archive['seal']))
    read(P/'leaveout/study.py',checks['progress50/leaveout/study.py'])
    catalog=json.loads(read(P/'lookup/Catalog.json','f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044'))
    known={r['label']:r['signature'] for r in catalog['registry'] if r['period']=='later' and not r['dated']}
    assert len(known)==21
    base=P/'robustness/round3/nominations.py'
    read(base,checks['progress50/robustness/round3/nominations.py'])
    rank=runpy.run_path(str(base))['rank_without']
    rule_set=json.loads(read(P/'Freeze.json',checks['progress50/Freeze.json']))['rules']
    formulas={}
    for label in ('costs/impulse','robustness/omit_jump'):
        path=P/label/'rule.py'
        read(path,rule_set[label])
        formulas[label]=runpy.run_path(str(path))['choose']
    venue=ROOT/'venue_public'
    cert=json.loads(read(venue/'Manifest.json','da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e'))
    start=int(datetime(2025,7,25,tzinfo=UTC).timestamp())
    prices={}
    for name,digest in cert['files'].items():
        raw=read(venue/name,digest)
        v=[]
        for n,row in enumerate(csv.DictReader(raw.decode('ascii').splitlines())):
            assert int(row['epoch'])==start+n*3600
            c=float(row['close'])
            assert isfinite(c) and c>0
            v.append(c)
        assert len(v)==12504
        prices[name[:-4]]=v
    lists={(s,label):[] for s in sorted(prices) for label in ('original',*formulas)}
    for t in range(168,12504,6):
        hist={s:series[t-168:t] for s,series in prices.items()}
        stats={s:features(v) for s,v in hist.items()}
        for omitted in prices:
            original=rank(stats,omitted)
            assert original!=omitted
            lists[omitted,'original'].append(original or '')
            for name,choose in formulas.items():
                lists[omitted,name].append(choose(hist,original) or '')
    schedules={}
    for (sym,rule),path in lists.items():
        assert len(path)==2056
        label='without/'+sym.lower()+'/'+rule
        original='full|'+sym+'|'+rule
        assert sum(map(bool,path))==archive['nonempty'][original]
        assert sha256(','.join(path).encode('ascii')).hexdigest()==known[label]==archive['assignments'][original]
        schedules[label]=path
    assert set(known)==set(schedules)
    raw=read(HERE/'breadth/Choices.csv',json.loads((HERE/'breadth/Receipt.json').read_bytes())['files']['Choices.csv'])
    proposal=list(csv.DictReader(raw.decode('ascii').splitlines()))
    assert len(proposal)==1948
    for n,r in enumerate(proposal):
        assert r['decision']==datetime.fromtimestamp(start+(168+6*n)*3600,UTC).strftime('%Y-%m-%dT%H:%MZ')
    tests=[]
    for window,first in [('full',0),('restart',1460)]:
        for feed in ('kucoin','binance'):
            trial={(t,r[feed]) for t,r in enumerate(proposal) if t>=first and r[feed]}
            for name,path in schedules.items():
                past={(t,path[t]) for t in range(first,len(proposal)) if path[t]}
                common,union=len(trial&past),len(trial|past)
                tests.append(dict(window=window,feed=feed,label=name,shared=common,union=union,
                                  stop=20*common>=19*union))
    assert len(tests)==84
    return dict(protocol='PIP-419',method='Membership and overlap only. No entry or exit prices.',
                original_length=2056,complete_fingerprints=21,inputs=pins,tests=tests,
                reject=any(t['stop'] for t in tests))


if __name__=='__main__':
    print(json.dumps(run(),sort_keys=True,indent=2))
