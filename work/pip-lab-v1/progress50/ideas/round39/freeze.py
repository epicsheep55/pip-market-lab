"""PIP-365. Pin the matched comparison, checks, prior records and pricing gaps."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
from io import StringIO
import csv
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
BASE=LAB.parent
SOURCE=LAB/'source'
OLD=LAB/'robustness/round29'
FEEDS=('kucoin','binance')
FEES=('0','200')
CASES=tuple(product(('full','restart'),FEEDS,FEES))
NAMES=('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
H=timedelta(hours=1)
START=datetime(2025,8,1,tzinfo=timezone.utc)
RESET=datetime(2026,8,1,tzinfo=timezone.utc)
END=datetime(2026,12,1,tzinfo=timezone.utc)
INPUTS={
    HERE/'Plan.md':'9ccd39e58b98f54f54b2b3ca6657a01fa7145c066d28c4e0eef1e6a1b087d809',
    HERE/'metrics.py':'3818b088bf839807aa0f87e277279afc68d02b737028d4596a8d28de2e70f0a8',
    HERE/'downside/test.py':'dca4dd181c5cefd626376ccdc1f9117ced6d5c521b6c68a002b11caba784389f',
    HERE/'downside/Evidence.txt':'b02ec8d54f80bc0a7ec2cc6bee2dee3a66c387e3e30129fee81609f38225155c',
    HERE/'recovery/Gaps.csv':'7fdd8dfd7eb9c03926782b710034fcf24b7029db53642bd842261247f33fb898',
    HERE/'recovery/Supplement.csv':'7db6af6907abe2e074bb1061830d2927068f081eabfb7c95510a5c019f3270b6',
    HERE/'recovery/Pins.json':'29b6446348f54700e378527718297f738c2d032cca75f9c9be85dd1bb90275d3',
    HERE/'recovery/Coverage.csv':'68d96dd5c8d89d65eba0b40d6391406f6a2fafe160c832e6d0a32596131df5b7',
    HERE/'recovery/inventory.py':'de3d9b3a01dc3380de94eec1e10a285d7d0baec0c4019d8c99e44ebc8c98e70b',
    HERE/'steady/Check.json':'6d93d2b616a14a6e57df73280b570e1806f42a8d8148efd94d8afb43f573769c',
    HERE/'retest/Freeze.json':'ac4185f235596f5cd7f297ffea94238a030fa4ca9b9fb0f45e196c1a810db8d9',
    HERE/'breadth/Receipt.json':'69c01342a9a0027b4bd9e9915c521181073ca9b7d65d0a0c1443936cea5cb3de',
    HERE/'dip/Timing.json':'dd3bcea267f735b6d5e0a68f7c26be7d28fa06bd700ada73bd9ebacc2afb0850',
    HERE/'critic/Frozen.json':'bf160c3570ceca3df10345ed3fca31b759b107e31ccb087eb8b4923985238c57',
    HERE/'breadth/Schedule.csv':'06da3e3aac79b04e38bad2472874c2214bc613bb8ecd7317fdeb689da133e1f3',
    HERE.parent/'round37/Release.json':'5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca',
    SOURCE/'Agreement.json':'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3',
    OLD/'Prices.json':'9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42',
    OLD/'median_day/Check.json':'b9d8c4c4ca296ac684da77de0004e45c2cc40fe73a610e28ea991b548f75f990',
    BASE/'teams/quantity_hold/Rules.json':'92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e',
    BASE/'teams/spot_fit_213/README.md':'995902dbe195940fbaf04e2c4c34a7abf6eda4980f2f59569792c6452c896922',
    BASE/'selection_gap/Plan.md':'bc76f9cb60d964bbec753b2dbc8b9db98eba12b5cb34927d362e51625fc2cb71',
    BASE/'selection_gap/Peers.md':'3816c97805f58f20dba595763309bd042317639e7185c1c2bae9caae39076a39'
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,strict=True))


def pack(obj):
    return (json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()


def save(name,data,create=False):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(data)
    assert path.read_bytes()==data,name
    return sha(path)


def encode(rows):
    buf=StringIO(newline='')
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode('ascii')


def key(r):
    return r['feed'],r['micro'],r['decision'],r['symbol']


def schedule():
    doc=load(HERE/'breadth/Receipt.json')
    assert doc['late']==doc['gaps']==0 and doc['reviews']==9744
    assert doc['files']['Schedule.csv']==sha(HERE/'breadth/Schedule.csv')
    assert not read(HERE/'breadth/Late.csv')
    original=read(SOURCE/'Picks.csv')
    pairs=read(HERE/'breadth/Schedule.csv')
    assert len(original)==1948 and len(pairs)==1780
    expected=[]
    counts={}
    timing=load(HERE/'dip/Timing.json')['windows']
    for f in FEEDS:
        dates=[]
        for i,old in enumerate(original):
            t=START+6*H*i
            assert datetime.fromisoformat(old['decision'])==t
            s=old[f]
            if s:
                assert s in NAMES and t+25*H<END
                expected.append(dict(feed=f,decision=old['decision'],symbol=s,restart=str(int(t>=RESET))))
                dates.append(t)
        for w,start in [('full',START),('restart',RESET)]:
            times=[t for t in dates if t>=start]
            overlap=sum(b-a<24*H for a,b in zip(times,times[1:]))
            assert timing[w]['feeds'][f]['overlap']==overlap
            assert len(times)==doc['summary'][w+'|'+f]['eligible']
            counts[w+'|'+f]=dict(nominations=len(times),adjacent_overlap=overlap)
    assert pairs==expected
    return pairs,counts


def inventory():
    pairs,counts=schedule()
    winners={(r['feed'],m,r['decision'],r['symbol']) for r in pairs for m in FEES}
    universe={(f,m,t,s) for f,m,t,_ in winners for s in NAMES}
    old=read(OLD/'Opportunities.csv')
    assert len(old)==len(winners)==3560 and {key(r) for r in old}==winners
    assert len(universe)==24920
    unmet=read(HERE/'recovery/Gaps.csv')
    gaps={key(r) for r in unmet}
    assert len(gaps)==len(unmet) and not gaps&winners and gaps<universe
    assert all(D(r['cap'])==D('.62') for r in unmet)
    supp=read(HERE/'recovery/Supplement.csv')
    extra={key(t) for t in supp}
    assert len(extra)==len(supp)==429 and extra<=universe-gaps-winners
    assert Counter(r['status'] for r in supp)==dict(ok=379,close=49,open=1)
    assert len(gaps)==16983
    for x in read(HERE/'recovery/Coverage.csv'):
        eligible={k for k in universe if k[:2]==(x['feed'],x['micro']) and
                  (x['window']=='full' or k[2]>='2026-08-01T00:00Z')}
        assert len(eligible)==int(x['possible'])==7*int(x['winners'])
        assert len(eligible&gaps)==int(x['gaps'])
        assert len(eligible&extra)==int(x['added_sales'])+int(x['added_refusals'])
        assert len(eligible-gaps)==int(x['known'])
    return dict(winners=len(winners),required=len(universe),new=len(gaps),
                reuse=len(universe)-len(gaps),counts=counts)


def freeze(create):
    if not __debug__ or sys.version_info[:2]!=(3,12) or not(sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated):
        raise SystemExit('Use Python 3.12 -B -I -S')
    inputs={p.relative_to(BASE).as_posix():v for p,v in INPUTS.items()}
    def require(path,digest):
        name=path.resolve().relative_to(BASE).as_posix()
        assert inputs.setdefault(name,digest)==digest,name
    doc=load(HERE/'breadth/Receipt.json')
    for name,pin in doc['inputs'].items():
        require(SOURCE/name,pin)
    for name,pin in load(SOURCE/'Receipt.json')['files'].items():
        require(SOURCE/name,pin)
    prices=load(OLD/'Prices.json')
    assert prices['missing']==prices['unresolved']==0 and prices['cap']=='0.62'
    require(OLD/'Opportunities.csv',prices['table'])
    assert prices['origin']['new']==load(OLD/'median_day/Check.json')['checked']
    for name,pin in prices['inputs'].items():
        require(LAB/name,pin)
    previous=HERE.parent/'round37'
    release=load(previous/'Release.json')
    for name in ('retest/New.csv','retest/Receipt.json','recovery/inventory.py','critic/accounts.py','critic/check.py'):
        require(previous/name,release['files'][name])
    require(HERE/'critic/check.py',load(HERE/'critic/Frozen.json')['program'])
    for name,pin in load(HERE/'recovery/Pins.json').items():
        require(LAB/name,pin)
    overlap=load(HERE/'steady/Check.json')
    assert overlap['extra_sale_keys']==379 and overlap['extra_zero_charge_refusals']==50
    for name,pin in overlap['inputs'].items():
        require(LAB/name,pin)
    for name,pin in load(HERE/'retest/Freeze.json').items():
        require(LAB/name,pin)
    require(HERE/'breadth/calendar_check.py',doc['program'])
    if create:
        for name in ('steady','dip','breadth','critic','retest','recovery','residual','expansion','downside'):
            folder=HERE/name
            assert any(folder.glob('*.py')),name
            for p in folder.iterdir():
                if p.is_file() and p.suffix in ('.py','.json','.csv'):
                    assert p.name not in ('Terms.csv','New.csv','Summary.csv','Sensitivity.csv','Eligibility.csv')
                    require(p,sha(p))
    else:
        for name,digest in load(HERE/'Freeze.json')['inputs'].items():
            require(BASE/name,digest)
    for name,pin in inputs.items():
        assert sha(BASE/name)==pin,name
    spec=dict(inputs=inputs,program=sha(HERE/'freeze.py'),schedule=doc['files']['Schedule.csv'],
              coverage=inventory(),feeds=FEEDS,fees=FEES,debit_cap='0.62',minimum_principal='0.42',
              coins=NAMES,exit='daily',peer_weight='equal within each matched decision, equal across decisions',
              reset='overlapping suffix',hypothetical_cash='8',new_market_evidence=0)
    return save('Freeze.json',pack(spec),create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(freeze(bool(sys.argv[1:])))
