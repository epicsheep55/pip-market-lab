"""PIP-377. Require unchanged decisions, complete hours, distinct design and prior controls."""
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
    'ideas/round43/retest/Freeze.json':'3bae713ad97405fb0490ef6641e976c0d895117765fed8ea2c86783971542565',
    'ideas/round43/downside/Evidence.txt':'ff921f17fb224a5b1c29448803864cf7f07d67e3fc71b911d8e93a957e3d705a',
    'ideas/round43/expansion/turnover.py':'4b6e4aed2bb505ba7e84ea90e638adff37f8d451f8eb9d0dbf74209fb950a5bb',
    'ideas/round43/residual/attribute43.py':'d018567d7aac373082149962cfa3cb837afecd2eb8ef90b05628683cbf6772a0',
    'ideas/round43/recovery/Pins.json':'929922fa5707a4bbda1964dd26df8c769f5df7ce57b03f35ea91bbb6aa8fbb44',
    'ideas/round43/recovery/Held.csv':'3fe92f65cd3053d99bf104fae5503e8992a51f73c7af8b3f79db53bddd1b5d6a',
    'ideas/round43/recovery/Coverage.csv':'6c64ffdf659d6a48db0d92f8e1fe1fedb8a64caf8069a200da9ac866acf9e234',
    'ideas/round43/Plan.md':'b8e8e543ac59a32b2f1142ba5d227cad91103e2f09e6bee2f7366457b74defee',
    'ideas/round43/breadth/Receipt.json':'9572e34c6bcaa61613a6ea342f2c01e99ac941d026ab3017486499a12f124e14',
    'ideas/round43/breadth/Hours.csv':'10590c97c780dbe320f51b10acc9f6cdf32b5bf38bcd0e6351705edef9eac821',
    'ideas/round43/breadth/Freeze.json':'0f0a0a9e911632b17c66b3845c7a086bb1ac4aff717a5db3a86c3c1a8bddcc4b',
    'ideas/round43/critic/check.py':'6490508a847a35b2fa275881e2c454da12bca67e1fa015ce260b869c5ec59c52',
    'ideas/round43/critic/Frozen.json':'5fdc07fdaef43f10679f0940876fa13f9054ef7bfc9cdabda0d0b7cc5834cf1f',
    'ideas/round43/critic/Coverage.json':'ecf58744566f1a07f058781d9f70b460091fc867d09eabf04ccb5075e78f1dbc',
    'ideas/round43/steady/Check.json':'c082eed61e9e5da50ddd1cb385a0361cdbec20ab132162021883cfdf2cbb2a1d',
    'ideas/round43/steady/Pins.json':'723a85627a1517627353e447eb35240e79972218f148233c0144401ebd4249b3',
    'ideas/round43/steady/check.py':'b9b266a4675975479c0c71db28852e151a4c437e97d82fed980c48a9a99f38c7',
    'ideas/round35/Release.json':'37313d68258fd209ef537814fdf479a65a0ec4a4e10a313b32be1361ac52a623',
    'ideas/round41/Release.json':'49aa0544fc879b16d20231013eb15657630a85c3f84495aa5b9faa0c237fc907',
    'ideas/round25/critic/check.py':'32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892',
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
    hours=set()
    repeats=Counter()
    for index,row in enumerate(source):
        t=stamp(row['decision'])
        assert t==datetime(2025,8,1)+index*6*HOUR
        for feed in FEEDS:
            if row[feed] and t+25*HOUR<END:
                symbol=row[feed]
                hours.update((feed,symbol,t+i*HOUR) for i in [-1,*range(1,26)])
                if t+49*HOUR<END and source[index+3][feed]==symbol:
                    repeats[feed]+=1
                    hours.update((feed,symbol,t+i*HOUR) for i in range(26,50))
                expected.update((feed,row['decision'],row[feed],fee) for fee in ('0','200'))
    assert len(appointments)==len(expected)==3560 and price.keys()==expected
    assert Counter(r['status'] for r in appointments)=={'ok':1901,'open':11,'close':1648}
    eligible={(f,d,s) for (f,d,s,m),r in price.items() if r['status']=='ok'}
    assert len(eligible)==951
    assert repeats==dict(kucoin=162,binance=170)
    bars=read(HERE/'breadth/Hours.csv')
    other=read(HERE/'critic/Hours.csv')
    assert len(bars)==len(hours)==len(other)==33292
    copy={(x['feed'],x['symbol'],stamp(x['hour'])):tuple(D(x[f]) for f in ('low','open','close')) for x in other}
    for r in bars:
        k=r['feed'],r['symbol'],stamp(r['hour'])
        hours.remove(k)
        low,start,close=[D(r[x]) for x in ('low','open','close')]
        assert all(p.is_finite() for p in (low,start,close)) and 0<low<=min(start,close)
        assert (low,start,close)==copy.pop(k),k
    assert not hours and not copy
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
    assert not novelty['economic_outcomes_read'] and not novelty['historical_prices_read']
    assert novelty['timing']['repeat_close_review_open']==[17,18,19]
    assert novelty['timing']['maximum_hours_held']==48
    assert novelty['inputs_sha256']==sha(HERE/'steady/Pins.json')
    audited=load(HERE/'critic/Coverage.json')
    critic=load(HERE/'critic/Frozen.json')
    assert audited['seal']==sha(HERE/'critic/Frozen.json')
    assert audited['hours']==sha(HERE/'critic/Hours.csv')
    assert audited['counts']==dict(kucoin=16764,binance=16528)
    assert critic['program']==sha(HERE/'critic/check.py')
    assert critic['plan']==extractor['plan']==sha(HERE/'Plan.md')
    assert audited['picks']==critic['picks']==sha(SOURCE/'Picks.csv')
    assert critic['control']==sha(SOURCE/'Accounts.csv')
    assert proof['rows']==33292 and proof['missing']==proof['duplicates']==0
    assert proof['files']['Hours.csv']==sha(HERE/'breadth/Hours.csv')
    assert proof['freeze']==sha(HERE/'breadth/Freeze.json')
    assert load(HERE/'dip/Tests.json')['passed']==25
    for name,digest in extractor['programs'].items():
        inputs['ideas/round43/breadth/'+name]=digest
    for name,digest in critic['pins'].items():
        assert inputs.setdefault('../'+name,digest)==digest,name
    for group in (prices['inputs'],extractor['inputs'],load(HERE/'steady/Pins.json'),load(HERE/'recovery/Pins.json')):
        for name,digest in group.items():
            assert inputs.setdefault(name,digest)==digest,name
    required='''dip/test.py dip/Tests.json downside/fixtures.py downside/test.py downside/account.py recovery/verify.py
        expansion/turnover.py expansion/test.py residual/attribute43.py residual/test.py
        recovery/Held.csv retest/Schema.md retest/primary.py retest/renew.py retest/test.py
        retest/Freeze.json critic/check.py critic/Frozen.json critic/Coverage.json critic/Hours.csv'''.split()
    for name in required:
        inputs['ideas/round43/'+name]=sha(HERE/name)
    for name,digest in load(HERE/'retest/Freeze.json').items():
        assert inputs.setdefault('../'+name,digest)==digest,name
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    assert len(read(HERE/'recovery/Held.csv'))==67 and len(read(HERE/'recovery/Coverage.csv'))==8
    data=dict(inputs=inputs,program=sha(HERE/'freeze.py'),schedule=sha(SOURCE/'Picks.csv'),
              hours=sha(HERE/'breadth/Hours.csv'),required_hour_keys=33292,fees=[0,200],
              feeds=FEEDS,counts=coverage(),decision_offset=24,repeat_offset=18,
              maximum_expiry=49,ordinary_open_offset=25,earlier_entries=prices['size'])
    return save('Freeze.json',pack(data),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
