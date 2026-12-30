"""PIP-395. Reconcile all dated diagnostics and verify novelty before measuring cash."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
from math import gcd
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
    'ideas/round49/breadth/Receipt.json':'db69ab69c80ff236d2aa06e4f0a6b8f80d665cebc3490cdaae67aef7a4cc99f9',
    'ideas/round49/critic/Scheduled.json':'67a0db82c6dfb1e2f9f0d6bbeed24e01186c8dd713a25546770189514ce0f33c',
    'ideas/round49/steady/Check.json':'707c6d37d67c3534a0605bc8afda383ae520961dddfb9c929f0a5b93cec813fb',
    'ideas/round49/Additional.json':'2c339475ec24124688a7fc1af2a57cc135f359567e655bc58232776f27223f1b',
    'ideas/round49/retest/Freeze.json':'6651e0640a0413e5ca036b4ab156b81a775e39e54480751c1c5f5ea7c8dc05f2',
    'ideas/round49/critic/Frozen.json':'abf16be17f5dcbc2bb1dd99da687d3b6fa44fc0ea51bc54045c8d0537ffb9ada',
    'ideas/round49/recovery/Pins.json':'9dacfccb9b07df2c4a955418e1727702415874a891b300b5da8335874839b46f',
    'ideas/round49/expansion/Logic.csv':'81cce32eff4c39641357d8c1f9718759671a1d9138ade7aa45d02b2b7d9b960c',
    'ideas/round49/downside/Evidence.txt':'9eab30c9a2b3b4ef9a7a4e4ab52ad16af4726e6ac88ee6dace3eb23a9af0cc83',
    'ideas/round49/Plan.md':'68289a073abb1065217747c723ab54a8500fc94c6bea2ccb46e45f31c2918e64',
    'ideas/round49/previous.py':'6554b2b5a9cccbaaf00d683827084dfabf1ff79bc820f802c957bf6828351b38',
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
        counts={}
        leaders=[]
        best=0
        scale=1
        for s in symbols:
            w,a,b=counts[s]=tuple(map(int,r[s].split('/')))
            # A rising coin cannot supply one of the four falls in PIP-388.
            assert a==int(base[s]) and 0<=a<=w<=int(base['down_hours'])<=24 and 0<=b<=24-w
            if w in (0,24):
                continue
            num=a*(24-w)-w*b
            den=w*(24-w)
            if not leaders or num*scale>best*den:
                best,scale,leaders=num,den,[s]
            elif num*scale==best*den:
                leaders.append(s)
        divisor=gcd(best,scale)
        normal=f'{best//divisor}/{scale//divisor}' if leaders else ''
        assert r['maximum']==normal and len(leaders)==int(r['ties'])
        reason=('market' if rises<4 else 'unscored' if not leaders else
                'nonpositive' if best<=0 else 'tie' if len(leaders)>1 else 'chosen')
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
    assert novelty['comparisons']==392 and not novelty['reject_95']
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
            assert not x['near'] and len(x['comparisons'])==98
            assert all(20*y['shared']<19*y['union'] for y in x['comparisons'].values())
            assert counts[f+'|'+w]['selected']==x['nominations']
    pairs=read(HERE/'breadth/Choices.csv')
    old_pairs=read(HERE.parent/'round47/breadth/Choices.csv')
    logic={(r['feed'],r['window']):r for r in read(HERE/'expansion/Logic.csv')}
    raw={(r['feed'],r['decision']):r for r in read(HERE.parent/'round47/breadth/Ranks.csv')}
    assert len(logic)==4
    for window,n in WINDOWS.items():
        for feed in FEEDS:
            new={(r['decision'],r[feed]) for r in pairs[-n:] if r[feed]}
            prior={(r['decision'],r[feed]) for r in old_pairs[-n:] if r[feed]}
            old_labels=dict(prior)
            new_labels=dict(new)
            logic_row=logic[feed,window]
            states=counts[feed+'|'+window]['states']
            assert int(logic_row['nonpositive'])==states.get('nonpositive',0)
            assert int(logic_row['all_raw_a_equal'])==n*7
            assert int(logic_row['retained'])==len(prior&new)
            assert int(logic_row['switch'])==len(new_labels.keys()&old_labels.keys())-len(new&prior)
            additions=new_labels.keys()-old_labels.keys()
            assert all(int(raw[feed,t]['ties'])>1 for t in additions)
            assert int(logic_row['added_from_tie'])==len(additions)
            assert int(logic_row['added_from_below'])==sum(
                int(raw[feed,t][new_labels[t]])<int(raw[feed,t]['maximum']) for t in additions)
            ref=novelty['windows'][window][feed]['comparisons']['ideas/round47|'+feed]
            assert (len(prior&new),len(prior|new))==(ref['shared'],ref['union'])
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
    assert (len(universe),archived,len(extra),len(unseen))==(284,254,0,30)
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
                prior_comparisons=476,market_rises=4,hourly_peer_declines=4,unique_max=True,
                peer_count=6,score='a/w - b/(24-w)',positive=True,exclude=[0,24],exploratory=True,
                prior_intervals=24,hours_per_interval=1,counts=counts)
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
