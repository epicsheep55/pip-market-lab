"""PIP-351. Require unchanged decisions, complete hours, distinct design and prior controls."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
SOURCE=LAB/'source'
PRICES=LAB/'robustness/round29'
RULES=LAB.parent/'teams/quantity_hold/Rules.json'
FEEDS=('kucoin','binance')
WINDOWS={'full':1948,'restart':488}
END=datetime(2026,12,1)
HOUR=timedelta(hours=1)
PINS={
    'ideas/round35/Plan.md':'db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164',
    'ideas/round35/breadth/Receipt.json':'e70f01e5fe2ae451524efd756e7df23950c1f18e7efc499d4631e5481a0ef15c',
    'ideas/round35/breadth/Hours.csv':'2a00a2c7861a9e3021d656fad15fc878c84c1422455bba79d87a6755e8ee0332',
    'ideas/round35/breadth/Freeze.json':'31c645f83e69eb852d7a2d97233300bbeef0bd3af3827e21f7e3620eeaa815a8',
    'ideas/round35/critic/check.py':'62e17e22d8d277d290a342a1a4069f59ca5c9810dbbb1075585bcfd9e41ede9d',
    'ideas/round35/critic/Frozen.json':'6d59a919e2842877c40054cbf7c712bf3be5fc4691736c6b8f324e823d0900cb',
    'ideas/round35/critic/Coverage.json':'8f12b87df32ce462ed940ade56c5c75a3dab2288fce4aa87c9585074d28927f4',
    'ideas/round35/steady/Check.json':'93f8147d23b8f201d00dadd0df860ef5f94ba4384e91743e314807a84ef91dc8',
    'ideas/round35/steady/check.py':'bc6ae9619578634516045e294da6308348ceb8314ff6534de641f99a8348303d',
    'ideas/round35/recovery/verify.py':'0cb96cb479409c81a59e1fcaaaa9e72684f8b46589464dee7b802ac860338b90',
    'ideas/round35/recovery/Reuse.csv':'f589d20be5a7ad029bf708d6828dbb30baa3152367549ec2015f355f70a72223',
    'ideas/round35/recovery/Pins.json':'e82a9abcfe47b35e7bbf3a7785857c8a0adbc53d91ae73b16b255565badc3cff',
    'ideas/round35/retest/exit_rule.py':'5f71373e62cb559a9c924d3165281a5ab79c0f62e53aa71af5d88641c803d7d8',
    'ideas/round31/Release.json':'e06d66d14262b897021753085f917d180bb00085bdbd99063f5194de6ae4a95e',
    'robustness/round29/Prices.json':'9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42',
    'robustness/round29/median_day/Check.json':'b9d8c4c4ca296ac684da77de0004e45c2cc40fe73a610e28ea991b548f75f990',
    'source/Choices.json':'ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c',
    'source/Receipt.json':'74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9',
    '../teams/quantity_hold/Rules.json':'92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e',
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


def stamp(s):
    return datetime.strptime(s,'%Y-%m-%dT%H:00Z')


def coverage():
    source=read(SOURCE/'Picks.csv')
    assert len(source)==1948
    appointments=read(PRICES/'Opportunities.csv')
    price={(r['feed'],r['decision'],r['symbol'],r['micro']):r for r in appointments}
    expected=set()
    for index,row in enumerate(source):
        t=stamp(row['decision'])
        assert t==datetime(2025,8,1)+index*6*HOUR
        for feed in FEEDS:
            if row[feed] and t+25*HOUR<END:
                expected.update((feed,row['decision'],row[feed],fee) for fee in ('0','200'))
    assert len(appointments)==len(expected)==3560 and price.keys()==expected
    assert Counter(r['status'] for r in appointments)=={'ok':1901,'open':11,'close':1648}
    eligible={(f,d,s) for (f,d,s,m),r in price.items() if r['status']=='ok'}
    assert len(eligible)==951
    hours={(f,s,stamp(d)+i*HOUR) for f,d,s in eligible for i in range(1,26)}
    bars=read(HERE/'breadth/Hours.csv')
    assert len(bars)==len(hours)==17236
    for r in bars:
        k=r['feed'],r['symbol'],stamp(r['hour'])
        hours.remove(k)
        low,start,close=[D(r[x]) for x in ('low','open','close')]
        assert all(p.is_finite() for p in (low,start,close)) and 0<low<=min(start,close)
    assert not hours
    return {f+'|'+w:dict(tested=sum(bool(r[f]) for r in source[-n:]),reviews=n)
            for w,n in WINDOWS.items() for f in FEEDS}


def freeze(create=False):
    if not __debug__ or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode) or sys.version_info[:2]!=(3,12):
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
    inputs['source/Picks.csv']=load(SOURCE/'Choices.json')['files']['Picks.csv']
    for name,digest in load(SOURCE/'Receipt.json')['files'].items():
        assert inputs.setdefault('source/'+name,digest)==digest
    proof=load(HERE/'breadth/Receipt.json')
    extractor=load(HERE/'breadth/Freeze.json')
    novelty=load(HERE/'steady/Check.json')
    assert novelty['source_visits']==38976 and novelty['source_accounts']==32
    assert novelty['source_offsets_from_D']['matched|daily|time']=={'25':943}
    audited=load(HERE/'critic/Coverage.json')
    assert audited['seal']==sha(HERE/'critic/Frozen.json')
    assert audited['hours']==proof['files']['Hours.csv'] and audited['offers']==prices['table']
    assert audited['checks']==dict(hours=17236,ok=1901,close=1648,open=11)
    for name,digest in audited['raw'].items():
        assert inputs.setdefault('../'+name,digest)==digest
    for name in ('downside/fixtures.py','downside/test.py','dip/Tests.json','dip/test.py',
                 'retest/Freeze.json'):
        inputs['ideas/round35/'+name]=sha(HERE/name)
    assert proof['rows']==17236 and proof['missing']==proof['duplicates']==0
    assert proof['files']['Hours.csv']==sha(HERE/'breadth/Hours.csv')
    assert proof['freeze']==sha(HERE/'breadth/Freeze.json')
    assert extractor['plan']==sha(HERE/'Plan.md')
    assert load(HERE/'dip/Tests.json')['passed']==20
    for name,digest in extractor['programs'].items():
        inputs['ideas/round35/breadth/'+name]=digest
    for name,digest in extractor['inputs'].items():
        assert inputs.setdefault('../'+name,digest)==digest
    for group in (prices['inputs'],novelty['inputs'],load(HERE/'recovery/Pins.json')):
        for name,digest in group.items():
            assert inputs.setdefault(name,digest)==digest,name
    for name,digest in load(HERE/'retest/Freeze.json').items():
        assert inputs.setdefault(name,digest)==digest,name
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    totals=read(HERE/'recovery/Reuse.csv')
    assert len(totals)==8 and sum(int(r['joined_sales']) for r in totals)==949
    assert sum(int(r['prior_open']) for r in totals)==1
    data=dict(inputs=inputs,program=sha(HERE/'freeze.py'),schedule=sha(SOURCE/'Picks.csv'),
              hours=sha(HERE/'breadth/Hours.csv'),required_hour_keys=17236,fees=[0,200],
              feeds=FEEDS,counts=coverage(),decision_offset=7,observation_offset=6,
              early_open_offset=8,ordinary_open_offset=25,earlier_entries=prices['size'])
    return save('Freeze.json',pack(data),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
