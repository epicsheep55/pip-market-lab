"""PIP-205 static methodology and adverse artificial paths. No actual observation reads."""
from fractions import Fraction
from hashlib import sha256
from math import floor
from pathlib import Path
import json
import sys


if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
        sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit('Use Python 3.12 -I -S -B')

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PINS={
    'scale_question/Plan.md':'063e0a1390d1dd4242adf146a797ed4c2870ac2f67d6f78c707fcf9c5f40c47a',
    'later_prices/Plan.md':'888852d84e336076a61a7d627ca5c3a7b4c1e0f5e5155cc258beceb05d2e4d32',
    'moving_size/Plan.md':'c6df4c76322712613dbe18a221c9b9a7cdec2860064f9b5265da724112937d1d',
    'moving_size/Schema.md':'f015218a97f1b1bcad93be0af1129c146b7dfcaab8823a70d812da4bcdb1eb9f',
    'moving_size/critic/Adverse.md':'cd6651c91f869b5b7725d6ffd212f093cf0bfedbd6d0ca0db7652ae49ebe094f',
    'moving_size/critic/account.py':'66b24c5a2e76f581ec2e023d4c8079192f747713ec82ccf0319d76d1395f11c7',
    'moving_size/critic/witness.py':'a1e7e2dc02cb3234971c105bf7629da29882d951c15bf075bab2085d8ef9e350',
}
for key,pin in PINS.items():
    assert sha256((ROOT/key).read_bytes()).hexdigest()==pin,key
sys.path.insert(0,str(HERE))
import account as A
import witness as W


def complete_shape():
    """Match only the three declared counts and time bounds. All ratios are invented."""
    artificial=[]
    for first,last,count in zip(A.EDGES,A.EDGES[1:],(124,124,83)):
        for i in range(count):
            decision=first+6*((last-first-30)*i//(6*(count-1)))
            r=(1.06,.99,1.03,1.02)[len(artificial)%4]
            artificial.append(A.stopped(decision,6) if i%37==1 else A.timed(decision,r))
    A.validate(artificial)
    assert len(artificial)==331
    results={}
    for rate,(q,f) in A.RATES.items():
        per={}
        output={}
        for label,moving in [('flat',False),('moving',True)]:
            for cut,count in ((A.YEAR,248),(A.FULL,331)):
                (base,ledger,monthly),(trim,smaller,_) = A.compare(artificial,rate,moving,cut)
                assert base['blocked'] is trim['blocked'] is None
                assert base['n']==count and trim['n']==count-1
                assert [e['d'] for e in smaller]==[e['d'] for e in ledger if e['d']!=base['best_d']]
                assert base['fixed']==count*2*f and trim['fixed']==(count-1)*2*f
                assert sum(m['net'] for m in monthly)==base['net']
                assert sum(m['buys'] for m in monthly)==sum(m['sales'] for m in monthly)==count
                for j,m in enumerate(monthly):
                    assert m['end']==m['cash']+m['carry']
                    if j in (5,11,15):
                        assert m['carry']==0
                for series in (ledger,smaller):
                    wallet=A.START
                    for record in series:
                        amount=record['p']
                        exact=Fraction(wallet*775,10000)
                        assert record['open']==wallet and amount+2*f<=wallet//10
                        assert (amount<=exact<amount+A.CENT if moving else amount==A.FLAT)
                        wallet+=record['credit']-record['debit']
                per[label,cut]=(base,ledger,monthly)
            first,year,ymonth=per[label,A.YEAR]
            full,whole,allmonth=per[label,A.FULL]
            assert year==whole[:248] and ymonth==allmonth[:12]
            assert full['net']-first['net']==sum(m['net'] for m in allmonth[-4:])
            counters=dict(above_principal=sum(x['p']>A.FLAT for x in whole),
                          above_all_in=sum(x['p']+2*f>A.OLD_CAP for x in whole))
            assert counters['above_all_in']<=counters['above_principal']
            assert counters['above_all_in']==full['old_violations']
            if not moving:
                assert not any(counters.values())
            output[label]=counters
        # The equal fixed charges cancel exactly when comparing the same
        # funded schedule. The separate floors still have to be retained.
        changes=[]
        for row,moving,flat in zip(artificial,per['moving',A.FULL][1],per['flat',A.FULL][1]):
            d,_,r,_=row
            assert d==moving['d']==flat['d']
            scale=((1_000_000-q)/1_000_000)**2
            pm,pf=moving['p'],flat['p']
            gap=floor(pm*scale*r)-floor(pf*scale*r)-(pm-pf)
            assert gap==moving['net']-flat['net']
            changes.append(gap)
        annual=per['moving',A.YEAR][0]['net']-per['flat',A.YEAR][0]['net']
        full=per['moving',A.FULL][0]['net']-per['flat',A.FULL][0]['net']
        assert annual==sum(changes[:248]) and full==sum(changes)
        assert full-annual==sum(changes[248:])
        results[rate]=output
    return dict(artificial=True,sale_counts=[124,124,83],prefix_equal=True,
                residual_counts=[247,330],paired_cash_identity=True,illustrative_exceedances=results)


def run():
    result=dict(synthetic_only=True,units='integer microdollars and relative UTC hours',
                sources=PINS,program=sha256(Path(__file__).read_bytes()).hexdigest(),
                chronology=W.chronology(),sizes=W.sizes(),deletion=W.deletion(),funding=W.funding(),
                carry=W.month_and_draw(),targets=W.targets(),horizons=W.horizons(),shape=complete_shape())
    payload=(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    out=HERE/'Proof.json'
    if not out.exists():
        with out.open('xb') as stream:
            stream.write(payload)
    assert out.read_bytes()==payload
    print(sha256(payload).hexdigest())


if __name__=='__main__':
    run()
