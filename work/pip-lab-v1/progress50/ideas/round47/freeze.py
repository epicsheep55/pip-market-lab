"""PIP-388. Reconcile all dated diagnostics and verify novelty before measuring cash."""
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
    'ideas/round47/Additional.json':'8a79a41fee0fb36497ba2292469ad3d5679852a6f50c9a22a0b72cf790b5f5b0',
    'ideas/round47/previous.py':'7ae8661196a371e7306e6aaa0a3c5add9be371d9b68d9c04d18cc078b0a37e1a',
    'ideas/round47/critic/Scheduled.json':'e3603085741fa791becc9ff3507369d03ce579e4da192f2ee5dc112fb8a16ba2',
    'ideas/round47/steady/Check.json':'501299bb4420300c54ad14e62a2918aee8c98bab9dfdbc32020219c91524766d',
    'ideas/round47/steady/Pins.json':'61e2f73f120f11eac15e462f49da189d9126b842f6e48c1c53977fba2267c4e7',
    'ideas/round47/recovery/Preflight.json':'72645797563b08767b112408de9432858109bbbaaee6c08e0cd2c8cde0264456',
    'ideas/round47/recovery/Pins.json':'49e73eccb62c313670884e21be82b7c81eeda1a1dd25724b75df14d54163be95',
    'ideas/round47/recovery/Gaps.csv':'ac05e25105cbe92dfce74e0d5e2b6a4034c2c722d343b5c34917b736c607f049',
    'ideas/round47/recovery/Supplement.csv':'08284bdf8cb03fd4450789fd1c5cb83fc127bec41c28fd63231c6e6ef85e3055',
    'ideas/round47/recovery/Coverage.csv':'61a3657ee79021238d67e411a473f9ce206551ab5607ae68cb563f0b45a8791a',
    'ideas/round47/critic/Frozen.json':'8e3c173dc87f8c40f7d36c43d6bb0e1ae8cf7aa847294f745ba6168c4b045517',
    'ideas/round47/critic/check.py':'224519db22c4bba2026377aba5d45925c4d893e80b91060f3410b2633d8089f4',
    'ideas/round47/retest/Freeze.json':'f678e3e98f254e003607547f7b3039e9e604791f97d8017c5340480b09c211ea',
    'ideas/round47/downside/Evidence.txt':'4d9ed571c031789473413cb70794c42834c62e471e3fc59e82859daf9da6bfa7',
    'ideas/round47/downside/test.py':'9a56e43efb46f550e3c6896383cd1682f594e4b40f442e5feb48e42bdeffd8df',
    'ideas/round47/breadth/Freeze.json':'fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf',
    'ideas/round47/breadth/gate.py':'07b458375ed1eb5749756bc5505aa48716ac67ca3d1c7dd2ada403673bed91bb',
    'ideas/round47/dip/Timing.json':'e6ee0d1d7c04074484c2348dfedc22923dbe0011ecd23c6fb6e7efedd604d9e0',
    'ideas/round47/steady/Preflight.json':'773c0a42bd669b8f98d9216ae48a503969bbd1b4fa90119da5720ce2c2fb51ff',
    'ideas/round47/breadth/Choices.csv':'a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7',
    'ideas/round47/breadth/Ranks.csv':'4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355',
    'ideas/round47/breadth/Receipt.json':'5d30995629899edda5d763b1c67a8b73bf2a8b54fb1b6f1a4d7393d311dff68e',
    'ideas/round47/Plan.md':'96b04c5aa701d49e2534c591100390782e3db430aee382ff8420d8225d362f32',
    'ideas/round43/Release.json':'575cc2cd671556c51829d3a5f717ead492600ec01ebe097c9664cee97279a3dc',
    'ideas/round41/Release.json':'49aa0544fc879b16d20231013eb15657630a85c3f84495aa5b9faa0c237fc907',
    'ideas/round37/Release.json':'5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca',
    'ideas/round37/critic/accounts.py':'f869293b472abbb7e051d58b767b82db404effe2c90216d0b05ccf3f5a1baf18',
    'ideas/round39/Release.json':'e2b8ff4c5e097651a740486fb8cd4e8eaf33b7b4462f53b409b01c2c4f791834',
    'ideas/round39/Agreement.json':'dcc8f6604db197470b5f695e4029b87be5bd11a195aea0c2f15b890cabc0721b',
    'ideas/round39/Terms.csv':'4648284f7ab70befcab5b44322283910b90c69ecc1e676f15100071392bf21fd',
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
        symbols='BNB BTC ETH SOL TAO XRP ZEC'.split()
        rises,down,high,ties=[int(r[n]) for n in ('rising','down_hours','maximum','ties')]
        points=tuple(int(r[name]) for name in symbols)
        assert 0<=rises<=7 and 0<=down<=24 and 1<=ties<=7
        assert 0<=min(points)<=max(points)==high<=down and sum(points)<=down*3
        assert points.count(high)==ties
        winner=symbols[points.index(high)] if rises>=4 and high>0 and ties==1 else ''
        assert r['winner']==winner
        values[k]=(rises,down,points,high,ties,winner)
    return values


def identity():
    schedule=read(HERE/'breadth/Choices.csv')
    assert schedule==read(HERE/'critic/Choices.csv') and len(schedule)==1948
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
                rises,down,points,high,ties,symbol=observations[feed,new['decision']]
                assert symbol==new[feed] and symbol in symbols|{''}
                reason=('market' if rises<4 else 'no_down' if down==0 else 'no_rise' if high==0 else
                        'tied' if ties!=1 else 'selected')
                states[reason]+=1
                if symbol:
                    names[symbol]+=1
                    ranked[rises]+=1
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
            assert Counter(report['reasons'])==Counter(chosen=states['selected'],market=states['market'],
                zero=states['no_down']+states['no_rise'],tie=states['tied'])
            counts[feed+'|'+window]=dict(tested=n,selected=states['selected'],prior=prior,
                states=dict(states),overlap=dict(overlap),names=dict(names),risers_when_chosen=dict(ranked))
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
        for folder in ('steady','dip','breadth','critic','recovery','downside','retest','expansion','residual'):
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
    assert novelty['comparisons']==384 and not novelty['reject_95']
    additional=load(HERE/'Additional.json')
    assert additional['complete_fingerprints']==21 and len(additional['tests'])==84 and not additional['reject']
    assert all(20*t['shared']<19*t['union'] for t in additional['tests'])
    for name,pin in additional['inputs'].items():
        assert sha(LAB.parent/name)==pin,name
    assert sha(HERE/'critic/check.py')==load(HERE/'critic/Frozen.json')['program']
    for name,pin in load(HERE/'retest/Freeze.json').items():
        assert sha(LAB.parent/name)==pin,name
    for w in WINDOWS:
        for f in FEEDS:
            x=novelty['windows'][w][f]
            assert not x['near'] and len(x['comparisons'])==96
            assert all(20*y['shared']<19*y['union'] for y in x['comparisons'].values())
            assert counts[f+'|'+w]['selected']==x['nominations']
    pairs=read(HERE/'breadth/Choices.csv')
    universe={(f,m,r['decision'],r[f]) for r in pairs for f in FEEDS for m in ('0','200')
              if r[f] and datetime.strptime(r['decision'],'%Y-%m-%dT%H:00Z')+25*HOUR<END}
    def term(r):
        return r['feed'],r['micro'],r['decision'],r['symbol']
    gaps=read(HERE/'recovery/Gaps.csv')
    supplement=read(HERE/'recovery/Supplement.csv')
    unseen={term(r) for r in gaps}
    extra={term(r) for r in supplement}
    assert unseen<=universe and extra<=universe-unseen
    assert len(unseen)==len(gaps)==518 and len(extra)==len(supplement)==28 and len(universe)==2538
    assert not {term(r) for r in read(HERE.parent/'round39/Terms.csv')}&(extra|unseen)
    assert all(r['cap']=='0.62' for r in gaps)
    archived=len(universe)-len(unseen)
    assert not {term(r) for r in read(HERE.parent/'round41/retest/New.csv') if r['cap']=='0.62'}&unseen
    for r in read(HERE/'recovery/Coverage.csv'):
        candidates={t for t in universe if t[:2]==(r['feed'],r['micro']) and
                    (r['window']=='full' or t[2]>='2026-08-01T00:00Z')}
        assert len(candidates)==int(r['in_horizon']) and len(candidates&unseen)==int(r['gaps'])
        assert len(candidates-unseen)==int(r['known'])
    frozen=dict(inputs=inputs,possible=len(universe),archived=archived,gaps=len(unseen),supplement=len(extra),program=sha(HERE/'freeze.py'),schedule=sha(HERE/'breadth/Choices.csv'),
                observations=sha(HERE/'breadth/Ranks.csv'),matched_diagnostics=3896,
                rules=sha(RULES),feeds=FEEDS,fees=[0,200],exit='daily',lookback=168,
                prior_comparisons=468,market_rises=4,hourly_declines=4,unique_max=True,minimum_points=1,
                prior_intervals=24,hours_per_interval=1,counts=counts)
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
