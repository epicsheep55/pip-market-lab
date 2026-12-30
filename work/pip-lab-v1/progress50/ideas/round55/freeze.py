"""PIP-409. Reconcile all dated diagnostics and verify novelty before measuring cash."""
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
    'ideas/round55/breadth/Receipt.json':'0b926851b6960ea9097b78c3e77a41bf8ee03e248fd654ee2289a6c64a3a7d9c',
    'ideas/round55/critic/Scheduled.json':'1bb9b72b67f59a24e7bcbefed2b9d74d37804603e6dbe40cbf2fa7a7d41218fb',
    'ideas/round55/steady/Check.json':'5bab4f5586b900e17154a5caec68371949462f04a2b30a722c76501999e174a3',
    'ideas/round55/Additional.json':'dbb6bbf46b3848ef6eaea8ada31308e7690eb2ddd5c13553079ac5a73c6c248e',
    'ideas/round55/retest/Freeze.json':'77f4bf267cf8a940ac4b4e3d0c2d32d3fd60822275832c1f2bc5d8578c9ea272',
    'ideas/round55/critic/Frozen.json':'36e3fb5fab146219213825666cbd1681bcb864000bff28011c57311030c8d64e',
    'ideas/round55/recovery/Pins.json':'401c39f8c873f99a4aa2471db54ae5b06807f9fffca7737e85ffca03f311f22b',
    'ideas/round55/expansion/Logic.csv':'a8955d44fde40221e7ecf1eedd7f6f7aad46d11e2d6691d634debe687fb61165',
    'ideas/round55/downside/Evidence.txt':'15489a4ee2f9ecc655b442025227e72888683ad45ed24eb84334fb08d91c90cf',
    'ideas/round55/dip/Timing.json':'63e9b2fbb89986c7f667e6ab707195e7ca5de99e0e86e051a413802134bbf3be',
    'ideas/round55/Plan.md':'9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52',
    'ideas/round55/previous.py':'e9e3f450226c8b1016c36f840953d2d58423eebf15001651eae25c967222c9c5',
    'ideas/round49/Release.json':'8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282',
    'ideas/round51/Release.json':'9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119',
    'ideas/round47/Release.json':'c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c',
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
    prior={(r['feed'],r['decision']):r for r in read(HERE.parent/'round47/breadth/Ranks.csv')}
    assert len(prior)==3896
    symbols='BNB BTC ETH SOL TAO XRP ZEC'.split()
    for r in rows:
        k=(r['feed'],r['decision'])
        assert k not in values
        base=prior[k]
        rises=int(r['rising'])
        assert 0<=rises<=7 and int(base['rising'])==rises
        counts={s:r[s] for s in symbols}
        assert all(len(bits)==6 and set(bits)<=set('01') for bits in counts.values())
        # No member of the bottom three can beat its six-peer median.
        for column in zip(*counts.values(),strict=True):
            assert column.count('1')<=4
        wins={s:bits.count('1') for s,bits in counts.items()}
        top=max(wins.values())
        leaders=[s for s in wins if wins[s]==top]
        assert int(r['maximum'])==top and int(r['ties'])==len(leaders)
        reason=('market' if rises<4 else 'zero' if not top else 'tie' if len(leaders)>1 else 'chosen')
        winner=leaders[0] if reason=='chosen' else ''
        assert r['winner']==winner
        values[k]=(rises,counts,reason,winner)
    assert values.keys()==prior.keys()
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
                rises,points,reason,symbol=observations[feed,new['decision']]
                assert symbol==new[feed] and symbol in symbols|{''}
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
            union=prior+states['chosen']-shared
            assert n==sum(states.values())==sum(overlap.values())
            assert states['chosen']>0 and 20*shared<19*union
            report=doc['counts'][feed+'|'+window]
            assert report['dates']==n and names==report['symbols']
            assert states==report['reasons'] and sum(report['reasons'].values())==n
            counts[feed+'|'+window]=dict(tested=n,selected=states['chosen'],prior=prior,
                states=dict(states),overlap=dict(overlap),names=dict(names),risers_when_chosen=dict(ranked))
    return counts


def freeze(create=False):
    if not __debug__ or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode) or sys.version_info[:2]!=(3,12):
        raise SystemExit('Use Python 3.12 -B -I -S')
    inputs=dict(PINS)
    for name,digest in inputs.items():
        assert sha(LAB/name)==digest,name
    for name in ('breadth/Choices.csv','retest/New.csv','retest/Receipt.json','recovery/Supplement.csv'):
        inputs['ideas/round49/'+name]=load(HERE.parent/'round49/Release.json')['files'][name]
    prior=load(HERE.parent/'round47/Release.json')['files']
    for name in ('Agreement.json','breadth/Choices.csv','breadth/Ranks.csv','Accounts.csv','Sales.csv','Reviews.csv',
                 'Monthly.csv','Summary.csv','retest/New.csv','recovery/Supplement.csv'):
        inputs['ideas/round47/'+name]=prior[name]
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
    assert novelty['comparisons']==400 and not novelty['reject_95']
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
            assert not x['near'] and len(x['comparisons'])==100
            assert all(20*y['shared']<19*y['union'] for y in x['comparisons'].values())
            assert counts[f+'|'+w]['selected']==x['nominations']
    pairs=read(HERE/'breadth/Choices.csv')
    logic={(r['feed'],r['window']):r for r in read(HERE/'expansion/Logic.csv')}
    assert len(logic)==4
    for prior_round in ('round47','round49'):
        old_pairs=read(HERE.parent/prior_round/'breadth/Choices.csv')
        for window,n in WINDOWS.items():
            for feed in FEEDS:
                new={(r['decision'],r[feed]) for r in pairs[-n:] if r[feed]}
                prior={(r['decision'],r[feed]) for r in old_pairs[-n:] if r[feed]}
                ref=novelty['windows'][window][feed]['comparisons']['ideas/'+prior_round+'|'+feed]
                assert (len(prior&new),len(prior|new))==(ref['shared'],ref['union'])
                assert 20*len(prior&new)<19*len(prior|new)
                if prior_round=='round47':
                    stats=logic[feed,window]
                    states=counts[feed+'|'+window]['states']
                    assert int(stats['positive_ties'])==states.get('tie',0)
                    assert int(stats['new_picks'])==len(new)
                    assert int(stats['retained'])==len(prior&new)
                    assert int(stats['switch'])==len(dict(prior).keys() & dict(new).keys())-len(prior&new)
                    assert int(stats['added'])==len(dict(new).keys()-dict(prior).keys())
                    assert int(stats['dropped'])==len(dict(prior).keys()-dict(new).keys())
    universe={(f,m,r['decision'],r[f]) for r in pairs for f in FEEDS for m in ('0','200')
              if r[f] and datetime.strptime(r['decision'],'%Y-%m-%dT%H:00Z')+25*HOUR<END}
    def term(r):
        return r['feed'],r['micro'],r['decision'],r['symbol']
    gaps=read(HERE/'recovery/Gaps.csv')
    supplement=read(HERE/'recovery/Supplement.csv')
    unseen={term(r) for r in gaps}
    extra={term(r) for r in supplement}
    assert unseen<=universe and extra<=universe-unseen
    assert len(unseen)==len(gaps) and len(extra)==len(supplement)
    assert len(universe)==2*sum(item['selected'] for case,item in counts.items() if case.endswith('|full'))-2*sum(
        bool(r[f]) for r in pairs[-4:] for f in FEEDS)
    assert not {term(r) for r in read(HERE.parent/'round39/Terms.csv')}&(extra|unseen)
    assert all(r['cap']=='0.62' for r in gaps)
    archived=len(universe)-len(unseen)
    assert (len(universe),archived,len(unseen))==(2018,1650,368)
    assert not {term(r) for r in read(HERE.parent/'round49/retest/New.csv') if r['cap']=='0.62'}&unseen
    assert not {term(r) for r in read(HERE.parent/'round41/retest/New.csv') if r['cap']=='0.62'}&unseen
    assert not {term(r) for r in read(HERE.parent/'round47/retest/New.csv') if r['cap']=='0.62'}&unseen
    assert len(read(HERE/'recovery/Coverage.csv'))==8
    for r in read(HERE/'recovery/Coverage.csv'):
        candidates={t for t in universe if t[:2]==(r['feed'],r['micro']) and
                    (r['window']=='full' or t[2]>='2026-08-01T00:00Z')}
        assert len(candidates)==int(r['in_horizon']) and len(candidates&unseen)==int(r['gaps'])
        assert len(candidates-unseen)==int(r['known'])
    frozen=dict(inputs=inputs,possible=len(universe),archived=archived,gaps=len(unseen),supplement=len(extra),program=sha(HERE/'freeze.py'),schedule=sha(HERE/'breadth/Choices.csv'),
                observations=sha(HERE/'breadth/Ranks.csv'),matched_diagnostics=3896,
                rules=sha(RULES),feeds=FEEDS,fees=[0,200],exit='daily',lookback=168,
                prior_comparisons=484,market_rises=4,unique_max=True,
                peer_count=6,score='strict wins vs median of six peers',positive=True,exploratory=True,
                endpoint_offsets=[-25,-21,-17,-13,-9,-5,-1],
                prior_intervals=6,hours_per_interval=4,counts=counts)
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
