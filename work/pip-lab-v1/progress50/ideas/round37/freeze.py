"""PIP-359. Reconcile all dated diagnostics and verify novelty before measuring cash."""
from collections import Counter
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
RULES=LAB.parent/'teams/quantity_hold/Rules.json'
FEEDS=('kucoin','binance')
WINDOWS={'full':1948,'restart':488}
HOUR=timedelta(hours=1)
END=datetime(2026,12,1)
PINS={
    'ideas/round37/Plan.md':'819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5',
    'ideas/round37/breadth/Receipt.json':'3da68f77424482b638950daae8e6d919a655c2214353e5acda9d16528f785270',
    'ideas/round37/breadth/Freeze.json':'21c2881db1534effbf701bd8df798a56e6271d02dc9e27397058a20c16bdc9fd',
    'ideas/round37/critic/Scheduled.json':'0e478640db61c4703b376c0711001d0b1d652b75f56c765e75a47f9139f33249',
    'ideas/round37/critic/Frozen.json':'60d2b25ca198dc4d306ba8ad01e54e54e87cd623decb1a768a616d6c918ebc5a',
    'ideas/round37/critic/Arithmetic.json':'2190c8d932ec6d7ee3cea1406c3e226653187a07dff06527921fa2b05b22abf5',
    'ideas/round37/dip/Timing.json':'0012899300c2325c80e62299193e094e797eb962d25dd10d90aba53e094c7d41',
    'ideas/round37/recovery/Coverage.csv':'fc49074d7be99cf4c129720d91eee99a469d932c13c9c9d94c6b9626cae4ace5',
    'ideas/round37/steady/Check.json':'d0c13043f49f0788df4cde7704dc2cf40a730c628178bce11da132b4d221a19f',
    'ideas/round37/retest/Freeze.json':'85bf084e5e7d311815288395a2b710ddf208674419d2444f10511b46e1f3f0b7',
    'ideas/round35/Release.json':'37313d68258fd209ef537814fdf479a65a0ec4a4e10a313b32be1361ac52a623',
    'ideas/round31/Release.json':'e06d66d14262b897021753085f917d180bb00085bdbd99063f5194de6ae4a95e',
    'ideas/round29/Release.json':'63e3afdafebb467b1db4d8470bcacf0bd840f6d14bf36842648d8f6256e34f48',
    'robustness/round29/Prices.json':'9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42',
    'robustness/round29/median_day/Check.json':'b9d8c4c4ca296ac684da77de0004e45c2cc40fe73a610e28ea991b548f75f990',
    'source/Choices.json':'ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c',
    'source/Receipt.json':'74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9',
    'source/Agreement.json':'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3',
    'transfer/Receipt.json':'4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315',
    'transfer/history.py':'482726a4a9406b89d73ab176d1e5495b4d5622f8f64c0855340007a9a0ad769b',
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


def diagnostics(folder):
    rows=read(HERE/folder/'Ranks.csv')
    assert len(rows)==3896
    values={}
    for r in rows:
        k=(r['feed'],r['decision'])
        assert k not in values
        rises,drops,ties=[int(r[n]) for n in ('risers','decliners','ties')]
        score=int(r['lowest']) if r['lowest'] else None
        assert 0<=rises<=7 and 0<=ties<=drops<=7
        if drops:
            assert 0<=score<=24 and ties>=1
        else:
            assert score is None
        assert bool(r['symbol'])==(rises>=4 and ties==1)
        values[k]=(rises,drops,score,ties,r['symbol'])
    return values


def identity():
    schedule=read(HERE/'breadth/Choices.csv')
    assert schedule==read(HERE/'critic/Schedule.csv') and len(schedule)==1948
    observations=diagnostics('breadth')
    assert observations==diagnostics('critic')
    for folder,name in [('critic','Scheduled.json'),('breadth','Receipt.json')]:
        doc=load(HERE/folder/name)
        for item,digest in doc['files'].items():
            assert sha(HERE/folder/item)==digest
    assert doc['missing']==doc['duplicates']==0
    assert doc['freeze']==sha(HERE/'breadth/Freeze.json')
    source=read(SOURCE/'Picks.csv')
    symbols=set(load(RULES))
    assert len(symbols)==7
    counts={}
    for window,n in WINDOWS.items():
        for feed in FEEDS:
            states=Counter()
            overlap=Counter()
            ranked=Counter()
            names=Counter()
            for i,(new,old) in enumerate(zip(schedule[-n:],source[-n:],strict=True)):
                t=END-6*(n-i)*HOUR
                assert old['decision']==new['decision']==t.strftime('%Y-%m-%dT%H:00Z')
                rises,drops,low,ties,symbol=observations[feed,new['decision']]
                assert symbol==new[feed] and symbol in symbols|{''}
                reason='market' if rises<4 else 'none' if not drops else 'tie' if ties!=1 else 'selected'
                states[reason]+=1
                if symbol:
                    names[symbol]+=1
                    ranked[low]+=1
                if old[feed]:
                    label='same' if old[feed]==symbol else 'switched' if symbol else 'old_only'
                else:
                    label='new_only' if symbol else 'both_empty'
                overlap[label]+=1
            shared=overlap['same']
            prior=shared+overlap['switched']+overlap['old_only']
            union=prior+states['selected']-shared
            assert n==sum(states.values())==sum(overlap.values())
            assert states['selected']>0 and 20*shared<19*union
            report=doc['counts'][feed+'|'+window]
            assert report['dates']==n and names==report['symbols']
            assert report['reasons']==dict(chosen=states['selected'],market=states['market'],
                                           no_decliner=states['none'],tie=states['tie'])
            counts[feed+'|'+window]=dict(tested=n,selected=states['selected'],prior=prior,
                states=dict(states),overlap=dict(overlap),names=dict(names),ranks=dict(ranked))
    return counts


def freeze(create=False):
    if not __debug__ or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode) or sys.version_info[:2]!=(3,12):
        raise SystemExit('Use Python 3.12 -B -I -S')
    inputs=dict(PINS)
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    assert sha(RULES)=='92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e'
    prices=load(PRICES/'Prices.json')
    assert prices['missing']==prices['unresolved']==0 and prices['cap']=='0.62'
    assert prices['origin']['new']==load(PRICES/'median_day/Check.json')['checked']
    inputs['robustness/round29/Opportunities.csv']=prices['table']
    inputs['source/Picks.csv']=load(SOURCE/'Choices.json')['files']['Picks.csv']
    for name,digest in load(SOURCE/'Receipt.json')['files'].items():
        assert inputs.setdefault('source/'+name,digest)==digest
    for name,digest in prices['inputs'].items():
        assert inputs.setdefault(name,digest)==digest
    if create:
        for folder in ('steady','dip','breadth','critic','recovery','downside','retest'):
            for path in (HERE/folder).glob('*'):
                if path.is_file() and path.suffix in ('.csv','.json','.py'):
                    assert path.name not in ('Sales.csv','Accounts.csv','Reviews.csv','Usage.csv','New.csv')
                    inputs.setdefault(path.relative_to(LAB).as_posix(),sha(path))
    else:
        for name,digest in load(HERE/'Freeze.json')['inputs'].items():
            assert inputs.setdefault(name,digest)==digest
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    counts=identity()
    novelty=load(HERE/'steady/Check.json')
    assert novelty['comparisons']==336
    assert sha(HERE/'critic/accounts.py')==load(HERE/'critic/Arithmetic.json')['code']
    for name,pin in load(HERE/'retest/Freeze.json').items():
        assert sha(LAB/name)==pin
    for w in WINDOWS:
        for f in FEEDS:
            x=novelty['windows'][w][f]
            assert not x['exact'] and not x['near']
            assert len(x['listed'])==44 and len(x['archive'])==40
            assert all(20*y['shared']<19*y['union'] for y in (*x['listed'].values(),*x['archive'].values()))
            assert counts[f+'|'+w]['selected']==x['nominees']
    frozen=dict(inputs=inputs,program=sha(HERE/'freeze.py'),schedule=sha(HERE/'breadth/Choices.csv'),
                observations=sha(HERE/'breadth/Ranks.csv'),matched_diagnostics=3896,
                rules=sha(RULES),feeds=FEEDS,fees=[0,200],exit='daily',lookback=168,
                market_rises=4,prior_intervals=24,hours_per_interval=6,counts=counts)
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
