"""Before replay, require exact peer counts, original calendars and checked daily coverage."""
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
SOURCE=LAB/'source'
PRICES=LAB/'robustness/round29'
FEEDS=('kucoin','binance')
PINS={
    'ideas/round29/Plan.md':'92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa',
    'ideas/round29/breadth/Receipt.json':'2e594bd2bf08d66268b14c7e7e94aa86b25dfaeebccbf0dd897e9c1181388a97',
    'ideas/round29/critic/Scheduled.json':'3d6f225658e5ee088c555060806e1b64def1e364bf6fb4c13398728f00b3e800',
    'ideas/round29/critic/Frozen.json':'c4f5bbb8e08faa489a9f6c88c2e7fbeb1b7c09cc371bf8c4273059c843ee177a',
    'ideas/round29/critic/check.py':'45649cca50ffe81decebbda33ada500df2e47f3ae4db22eee1708f7bab82aaa2',
    'ideas/round29/steady/Check.json':'e88bcdfed7e90371737fdf0f11f01329be5a19491be55095b7e80e161ce1d759',
    'ideas/round29/dip/Timing.json':'5dfdd04ad17027323b1ac5890fff97bee9bb0a7e5ef65653158a6c7fd0210877',
    'ideas/round27/Agreement.json':'c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba',
    'robustness/round29/Prices.json':'9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42',
    'robustness/round29/median_day/Check.json':'b9d8c4c4ca296ac684da77de0004e45c2cc40fe73a610e28ea991b548f75f990',
    'source/Receipt.json':'74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9',
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,strict=True))


def load(path):
    return json.loads(path.read_bytes())


def pack(obj):
    return (json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()


def save(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha(path)


def ballots(name,label):
    rows=read(HERE/name/'Peers.csv')
    result={(r['decision'],r['feed']):(r[label],int(r['peers']),int(r['retained'])) for r in rows}
    assert len(rows)==len(result)==1780
    return result


def selections():
    a=ballots('breadth','symbol')
    b=ballots('critic','original')
    assert a==b
    records=read(HERE/'breadth/Choices.csv')
    assert len(records)==1948 and records==read(HERE/'critic/Schedule.csv')
    original=read(SOURCE/'Picks.csv')
    expected=set()
    for i,(row,old) in enumerate(zip(records,original,strict=True)):
        d=datetime(2025,8,1)+timedelta(hours=6*i)
        assert old['decision']==row['decision']==d.strftime('%Y-%m-%dT%H:00Z')
        for feed in FEEDS:
            if not old[feed]:
                assert not row[feed] and (row['decision'],feed) not in a
                continue
            assert i>0
            original_symbol,count,keep=a[row['decision'],feed]
            assert original_symbol==old[feed] and 0<=count<=6
            assert keep==int(count>=4)
            assert row[feed]==(old[feed] if keep else '')
            for fee in ('0','200'):
                expected.add((feed,fee,row['decision'],original_symbol))
    # Key preflight only. Do not read the monetary fields into the candidate schedule.
    prices=read(PRICES/'Opportunities.csv')
    present={(x['feed'],x['micro'],x['decision'],x['symbol']) for x in prices}
    assert len(prices)==len(present)==3560 and present==expected
    return records


def freeze(create=False):
    if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2]!=(3,12):
        raise SystemExit('Use Python 3.12 -B -I -S')
    inputs=dict(PINS)
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    prices=load(PRICES/'Prices.json')
    assert prices['missing']==prices['unresolved']==0 and prices['cap']=='0.62'
    assert prices['origin']['new']==load(PRICES/'median_day/Check.json')['checked']
    inputs['robustness/round29/Opportunities.csv']=prices['table']
    inputs['robustness/round29/Scope.md']=prices['scope']
    inputs['robustness/round29/opportunities.py']=prices['program']
    novelty=load(HERE/'steady/Check.json')
    for document in [prices,novelty]:
        for name,digest in document['inputs'].items():
            assert inputs.setdefault(name,digest)==digest,name
    for name,digest in load(SOURCE/'Receipt.json')['files'].items():
        assert inputs.setdefault('source/'+name,digest)==digest
    selected=load(HERE/'breadth/Receipt.json')
    for name,digest in selected['files'].items():
        assert inputs.setdefault('ideas/round29/breadth/'+name,digest)==digest
    inputs['ideas/round29/breadth/Freeze.json']=selected['freeze']
    independent=load(HERE/'critic/Scheduled.json')
    inputs['ideas/round29/critic/Schedule.csv']=independent['schedule']
    inputs['ideas/round29/critic/Peers.csv']=independent['peers']
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    active=selections()
    for w,n in [('full',1948),('restart',488)]:
        for f in FEEDS:
            x=novelty['windows'][w][f]
            assert not x['daily_exact'] and not x['catalog_exact']
            assert not x['daily_near'] and not x['catalog_near']
            assert x['daily_min_excluded_purchases']>0
            count=sum(bool(row[f]) for row in active[-n:])
            assert count==x['nominees']==selected['counts'][f+'|'+w]['retained']
    frozen=dict(inputs=inputs,program=sha(HERE/'freeze.py'),schedule=independent['schedule'],
                matched_peers=1780,feeds=FEEDS,fees=[0,200],exit='daily',
                d_minus_hours=[169,1],other_assets=6,required_strictly_positive=4,
                counts=selected['counts'],daily_keys=prices['size'])
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
