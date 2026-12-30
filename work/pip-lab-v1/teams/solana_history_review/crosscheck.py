"""Second arithmetic and overlap checks based on fractions and all-pairs comparisons."""
from pathlib import Path
from decimal import Decimal,localcontext
from fractions import Fraction
from collections import Counter
from random import Random
import hashlib,sys,runpy,json

HERE=Path(__file__).resolve().parent
assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
module=runpy.run_path(str(HERE/'fixtures.py'))
V=module['v']
frozen=(HERE/'Fixtures.json').read_bytes()
assert V.sha(frozen)=='1fa29f4249465aa80578e0bb4adf4874ae45e8b73e3d9f258c90aed55acdec55'
for n,h in json.loads(frozen)['inputs'].items():assert V.sha((HERE/n).read_bytes())==h
row=module['bar']
bundle=module['package']


def rates():
    rng=Random(95)
    totals=Counter()
    with localcontext() as ctx:
        ctx.prec=100
        one=Decimal('1e-24')
        for n in range(384):
            floor=Decimal(rng.randint(1,10**13))/10**8
            upper=floor+Decimal(rng.randint(1,10**7))/10**8
            volume=Decimal(rng.randint(1,10**16))/10**8
            share=volume/4
            for t in (False,True):
                for above in (False,True):
                    for perturbation in (-1,0,1):
                        price=upper*Decimal('1.001') if above else floor*Decimal('.999')
                        subject=(share if t else volume)*price+one*perturbation
                        values={1:floor,2:upper,3:floor,4:upper,5:volume,7:volume*floor,9:share,10:share*floor}
                        values[10 if t else 7]=subject
                        fields=row(change={k:format(x,'f') for k,x in values.items()})
                        result=V.quality(fields)
                        # Divide the quoted turnover directly using exact fractions.
                        observed=Fraction(fields[10 if t else 7])/Fraction(fields[9 if t else 5])
                        inside=(Fraction(fields[3])*Fraction(999,1000)<=observed
                                <=Fraction(fields[2])*Fraction(1001,1000))
                        expected='' if inside else 'taker_turnover' if t else 'turnover'
                        assert result==expected,(n,t,above,perturbation)
                        totals[result or 'valid']+=1
    return dict(totals)


def pairwise():
    rng=Random(950)
    labels=Counter()
    bundles=0
    for ym,first,q in [('2024-12',1733011200,1000),('2025-01',1735689600,10**6)]:
        for _ in range(50):
            spans=[]
            h=3600*q
            for k in range(80):
                opening=(first+3600*k)*q
                if rng.randrange(3):
                    spans.append((opening,opening+h-1-rng.choice([0,0,0,1])))
                if rng.randrange(2):
                    a=opening+rng.randrange(1,h)
                    spans.append((a,a+rng.randrange(h)))
            sample=[row(change={0:a,6:b}) for a,b in spans]
            archive,check=bundle(sample,ym=ym)
            actual,info,missing=V.decode(module['PAIR'],ym,archive,check)
            expected=[]
            counts=Counter()
            for j,(a,b) in enumerate(spans):
                if any(i!=j and max(a,x)<=min(b,y) for i,(x,y) in enumerate(spans)):
                    counts['overlap']+=1
                elif a%h:counts['off_hour']+=1
                elif b-a+1!=h:counts['truncated']+=1
                else:expected.append(a//q)
            assert [item[1] for item in actual]==expected
            assert set(missing)==set(range(first,first+31*86400,3600))-set(expected)
            assert info['discarded']==dict(counts)
            bundles+=1
            labels.update(counts)
            labels['usable']+=len(expected)
    return dict(month_archives=bundles,intervals=labels.total(),classified=dict(labels))


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    result=dict(ratios=rates(),time=pairwise(),script=V.sha(Path(__file__).read_bytes()),fixture=V.sha(frozen))
    data=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    name=HERE/'Crosscheck.json'
    if sys.argv[1:]:
        with name.open('xb') as f:f.write(data)
    assert name.read_bytes()==data
    print('Verified',V.sha(data),result['ratios'],result['time'])
