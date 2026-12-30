"""PIP-419. Reconcile all dated diagnostics and verify novelty before measuring cash."""
from collections import Counter
import csv
from fractions import Fraction as F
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
    'ideas/round57/breadth/Receipt.json':'4d7017bb85d544f439e9543cbcc4c3e9057ee4a26d1a03e0ef07968c21398fbd',
    'ideas/round57/critic/Scheduled.json':'18a40b1ce51bc3e3656b71d1a416038b5358c9f145d5afb829aeef0ea073573f',
    'ideas/round57/steady/Check.json':'9911ee08ed6455a75125fbac22beea424e5e6556de65d7b0deda7e08a1e2113a',
    'ideas/round57/Additional.json':'234657d044de145f6c706b72de79177a0b3688aefa9d6e310b524e5f28c57cda',
    'ideas/round57/retest/Freeze.json':'a97348f232dd17669ecc30ad3a82e6fe98374a63ee256a7fbe5638ab741a7ba7',
    'ideas/round57/critic/Frozen.json':'af6149681a0fed8ccbe04448efd7205b869b2e5438b6f3fa5256314179e0b3eb',
    'ideas/round57/recovery/Pins.json':'35cca7a79e4574936b047524efc9b736e6d51138e8d92f8be2595dd6a8adbf31',
    'ideas/round57/expansion/Logic.csv':'bb7ef2e78910dcdc76064db08349d9410d87043a22d240ad0e69f27c6df2081b',
    'ideas/round57/downside/Evidence.txt':'b2675d54bdd72371580a294376718c370342ba9fd7c6111a64318c9d5c7f7de1',
    'ideas/round57/dip/Timing.json':'8d3ea166bf17263d2a27f3842d8d210d48203e9d39b8a2ebea8aeeb3bb1198bf',
    'ideas/round57/Plan.md':'f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139',
    'ideas/round57/previous.py':'9258163fbb81e7949e4971651c34ff6b306a756e3f4e3ca3881a52297192d33a',
    'ideas/round57/recovery/Gaps.csv':'b9c9e8dc25cf52dac512d0b517b07c066ceedf9e85a4847621624fb6c7d5111b',
    'ideas/round57/recovery/Supplement.csv':'ce1ad73fd73416e77faabf59fa1b7d39e5fabeac8759f832bbbd039cf62b3575',
    'ideas/round57/residual/attribute57.py':'aa74c6a34dd1d6466c8dce8d72630a51981b4118369ee11b029f1b7c03aff62d',
    'ideas/round57/dip/test.py':'7a0fcd9232e45e8f717529bb33f4914377d50ee2dbddbe08662f9cdcc08ccc82',
    'ideas/round57/breadth/Freeze.json':'4f18b0b10922f3e6fb36be68abdd62d86b6f25569e60dee0830f6d29eff983ba',
    'ideas/round55/Release.json':'4624f644c5a0966e07a5b8e88250743af36d4f34956dd994546eb35e2c8305e6',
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


def test_order(r,p0,p1,charge):
    # Third arithmetic check from the published close endpoints using rationals.
    # Require the same units to fit sale bounds at stress and at the later reference.
    tick,step=r['tick'],r['step']
    up,down=F(1001,1000),F(999,1000)
    cost=F(charge,10**6)
    buy=-((-p0*up)//tick)*tick
    size=((F(62,100)-cost)//(buy*up*step))*step
    debit=buy*size*up+cost
    assert debit<=F(62,100)<debit+buy*step*up
    def valid(price):
        return (price>0 and price%tick==size%step==0 and r['minimum']<=size<=r['maximum']
            and max(r['min_funds'],r['quote_min'])<=size*price<=r['quote_max'])
    if (size*buy<F(42,100) or not valid(buy) or not valid((buy*F(85,100)*down//tick)*tick)):
        return 'buy',()
    sale=(p1*down//tick)*tick
    if not valid(sale):
        return 'sell',()
    credit=size*sale*down-cost
    return ('pass' if credit>debit else 'nonpositive'),(size,buy,sale,debit,credit,credit-debit)


def diagnostics(folder):
    rows=read(HERE/folder/'Ranks.csv')
    assert len(rows)==3896
    values={}
    prior={(r['feed'],r['decision']):r for r in read(HERE.parent/'round47/breadth/Ranks.csv')}
    assert len(prior)==3896
    gates=read(HERE/folder/'Guard.csv')
    orders={}
    rules={s:{k:F(v) for k,v in limits.items()} for s,limits in load(RULES).items()}
    assert len(gates)==2*sum(bool(row['winner']) for row in prior.values())
    fields='units buy sell debit credit net'.split()
    for g in gates:
        k=(g['feed'],g['decision'])
        micro=int(g['micro'])
        assert micro in (0,200) and (k,micro) not in orders
        assert prior[k]['winner']==g['symbol'] and g['symbol'] in rules
        p0,p1=F(g['prior']),F(g['latest'])
        assert p0>0 and p1>0
        expected,amounts=test_order(rules[g['symbol']],p0,p1,micro)
        assert g['status']==expected
        if amounts:
            assert tuple(F(g[f]) for f in fields)==amounts
        else:
            assert all(g[f]=='' for f in fields)
        orders[k,micro]=(expected,p0,p1)
    for r in rows:
        k=(r['feed'],r['decision'])
        assert k not in values
        base=prior[k]
        nominee=base['winner']
        assert r['candidate']==nominee
        statuses=r['base'],r['extra']
        if nominee:
            assert statuses==(orders[k,0][0],orders[k,200][0])
            assert orders[k,0][1:]==orders[k,200][1:]
        else:
            assert statuses==('blank','blank')
        winner=nominee if statuses==('pass','pass') else ''
        assert r['winner']==winner
        reason='chosen' if winner else 'veto' if nominee else 'blank'
        values[k]=(int(base['rising']),statuses,reason,winner)
    assert values.keys()==prior.keys()
    return values,orders


def identity():
    schedule=read(HERE/'breadth/Choices.csv')
    assert schedule==read(HERE/'critic/Choices.csv') and len(schedule)==1948
    observations,orders=diagnostics('breadth')
    assert (observations,orders)==diagnostics('critic')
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
            assert report['reasons'].get('chosen',0)==states['chosen'] and sum(report['reasons'].values())==n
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
        inputs['ideas/round55/'+name]=load(HERE.parent/'round55/Release.json')['files'][name]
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
    assert novelty['comparisons']==408 and not novelty['reject_95']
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
            assert not x['near'] and len(x['comparisons'])==102
            assert all(20*y['shared']<19*y['union'] for y in x['comparisons'].values())
            assert counts[f+'|'+w]['selected']==x['nominations']
    pairs=read(HERE/'breadth/Choices.csv')
    logic={(r['feed'],r['window']):r for r in read(HERE/'expansion/Logic.csv')}
    assert len(logic)==4
    for prior_round in ('round47','round49','round55'):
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
                    assert new<prior
                    assert len(prior-new)==states.get('veto',0)
                    assert n-len(prior)==states.get('blank',0)
                    assert int(stats['raw_picks'])==len(prior)
                    assert int(stats['new_picks'])==len(new)
                    assert int(stats['dropped'])==len(prior-new)
                    assert int(stats['both_blank'])==n-len(prior)
                    fees=Counter((r['base'],r['extra']) for r in read(HERE/'breadth/Ranks.csv')
                        if r['feed']==feed and r['decision']>=pairs[-n]['decision'] and r['candidate'])
                    assert all(int(stats['base_'+a+'_extra_'+b])==v for (a,b),v in fees.items())
                    assert sum(fees.values())==len(prior) and fees['pass','pass']==len(new)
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
    assert 0<=len(unseen)<=158
    assert (len(universe),archived,len(unseen),len(extra))==(1254,1152,102,18)
    assert not {term(r) for r in read(HERE.parent/'round55/retest/New.csv') if r['cap']=='0.62'}&unseen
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
                prior_comparisons=492,market_rises=4,unique_max=True,
                basis='PIP-388',prior_notional_round_trips=len(read(HERE/'breadth/Guard.csv')),
                guard=sha(HERE/'breadth/Guard.csv'),notional_cap='0.62',strictly_positive_at_both=True,
                endpoint_offsets=[-25,-1],exploratory=True,counts=counts)
    return save('Freeze.json',pack(frozen),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
