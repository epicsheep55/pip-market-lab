"""PIP-371. Reconcile all dated diagnostics and verify novelty before measuring cash."""
from collections import Counter
from math import gcd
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
    'ideas/round41/recovery/Gaps.csv':'fff47503357a2834deac6399ded0f5d66bc1b5b216c9e9132a52558c6e083f01',
    'ideas/round41/recovery/Supplement.csv':'139e115924967e29a825384c31f79cecf97288878d88beef033b874196d5882c',
    'ideas/round41/recovery/Coverage.csv':'bec98ffd878622a87ce34f102ca10893719f8a0ba0a7c3a5ec4fa7b5f33d84f1',
    'ideas/round41/retest/Freeze.json':'c7183fe3743ce6b9c355b5e4c9f7f95ac703e1e215b978b8213f4c2a16a9fc1f',
    'ideas/round41/steady/Check.json':'9cc0ae868a61ab788a029e968c2fb29cb9d9bf62c328cf5f4ed364eeed0f3900',
    'ideas/round41/breadth/Choices.csv':'532ce124217bb929f2f353a2305d8df6fd166db7a78524e5f6e6f7449f090182',
    'ideas/round41/breadth/Ranks.csv':'da38845a72037611c960da73cf222d7eecd2cd47a29cfc947ece1e5e0d9ed9b6',
    'ideas/round41/breadth/Receipt.json':'ae08e45337ec6ad32189ade22a54f2a00e4340f0683c8ce6cc7101e795b39870',
    'ideas/round41/breadth/Freeze.json':'089db2184757d25f682c7287b53116965980714dac025fb0049ebc53d651e6f3',
    'ideas/round41/critic/Scheduled.json':'e7926b53dee7419131e277dbac5db4e7acad31f1164f9246853c53515570fef9',
    'ideas/round41/steady/check.py':'e559f8b057e62774ae479ce91666c704ce816b3b1e7a664c08357fa0f33328e1',
    'ideas/round41/Plan.md':'5c85e89e50a1d95083d6e8fc3e1e5d80c92645cfc5b0d53e322fbafe5364d0fd',
    'ideas/round41/dip/Timing.json':'6d06e3e79555d9d45bfdf798492369979223b0cc78e7c918b9d12e53a5eacd77',
    'ideas/round41/downside/Evidence.txt':'143b0b541d79c0461254e64f0287befb5e11509f6d9eb4ec428e1afec78f86b7',
    'ideas/round41/breadth/gate.py':'389e139cab6fa4b4e7c83eb20f6acb96531f92f8c4b20d012f407613d7a67d33',
    'ideas/round41/critic/Frozen.json':'37ebad158c201748ae4d29502358080320af76279ad8d8e543d6a5a314c11e34',
    'ideas/round41/critic/check.py':'318a6516e7afe8fe3c5e03edff3e22f0cc66fa5de91cff8f7d78798cf5f1ec65',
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
        rises,n,d,ties=[int(r[n]) for n in ('risers','minimum_numerator','minimum_denominator','ties')]
        assert 0<=rises<=7 and 1<=ties<=7 and n>=0 and d>0 and gcd(n,d)==1
        assert bool(r['symbol'])==(rises>=4 and ties==1)
        values[k]=(rises,n,d,ties,r['symbol'])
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
                rises,numerator,denominator,ties,symbol=observations[feed,new['decision']]
                assert symbol==new[feed] and symbol in symbols|{''}
                reason='market' if rises<4 else 'tied' if ties!=1 else 'selected'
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
            assert Counter(report['reasons'])==Counter(chosen=states['selected'],market=states['market'],tied=states['tied'])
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
    assert novelty['comparisons']==352 and not novelty['reject_95']
    assert sha(HERE/'critic/check.py')==load(HERE/'critic/Frozen.json')['program']
    for name,pin in load(HERE/'retest/Freeze.json').items():
        assert sha(LAB.parent/name)==pin,name
    for w in WINDOWS:
        for f in FEEDS:
            x=novelty['windows'][w][f]
            assert not x['exact'] and not x['near']
            assert len(x['listed'])==44 and len(x['archive'])==44
            assert all(20*y['shared']<19*y['union'] for y in (*x['listed'].values(),*x['archive'].values()))
            assert counts[f+'|'+w]['selected']==x['nominees']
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
    assert len(unseen)==len(gaps)==1096 and len(universe)==3758 and len(extra)==len(supplement)==24
    assert not {term(r) for r in read(HERE.parent/'round39/Terms.csv')}&(extra|unseen)
    assert all(r['cap']=='0.62' for r in gaps)
    archived=len(universe)-len(unseen)
    assert Counter(r['status'] for r in supplement)==dict(ok=18,close=6)
    for r in read(HERE/'recovery/Coverage.csv'):
        candidates={t for t in universe if t[:2]==(r['feed'],r['micro']) and
                    (r['window']=='full' or t[2]>='2026-08-01T00:00Z')}
        assert len(candidates)==int(r['in_horizon']) and len(candidates&unseen)==int(r['gaps'])
        assert len(candidates-unseen)==int(r['known'])
    frozen=dict(inputs=inputs,possible=len(universe),archived=archived,gaps=len(unseen),supplement=len(extra),program=sha(HERE/'freeze.py'),schedule=sha(HERE/'breadth/Choices.csv'),
                observations=sha(HERE/'breadth/Ranks.csv'),matched_diagnostics=3896,
                rules=sha(RULES),feeds=FEEDS,fees=[0,200],exit='daily',lookback=168,
                market_rises=4,prior_intervals=24,hours_per_interval=1,counts=counts)
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))

