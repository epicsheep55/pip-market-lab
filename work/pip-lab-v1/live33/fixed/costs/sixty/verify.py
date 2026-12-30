"""Independent local reproduction. No input CLI, collector, order path or writable output."""
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
import json
from math import floor, inf, nextafter
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
OPERATOR=HERE.parents[1]/'operator'
FILES=('Plan.md','Review.md','Owners.json','debit.py','verify.py','Result.json',
       'reversal/parity.py','reversal/reserve.py','reversal/Source.md',
       'critic/proof.py','critic/holds.py','critic/Source.md')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def pack(x):
    return (json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def load(name):
    return run_path(str(HERE/(name+'.py')))


def pins():
    assert digest(HERE/'Plan.md')=='b092d83234b201e8d193529ee6af330ce70f9a7155cbcffb69ebebd212cce1f2'
    assert digest(OPERATOR/'sixty/Plan.md')=='700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860'
    manifest=OPERATOR/'trial03.json'
    assert digest(manifest)=='0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6'
    files=json.loads(manifest.read_bytes())
    for k in ('data/reference_rate.py','agents/proof.py','agents/trade.py','live/admission.py',
              'live/preflight.py','core/models.py','core/limits.py','agents/common.py'):
        assert digest(OPERATOR/'trial03'/k)==files[k]
    assert 'Decimal(str(float(rate))) != rate' in (OPERATOR/'trial03/data/reference_rate.py').read_text('utf8')


def intervals(m):
    """Check both sides of each analytical interval against the staged sizing function."""
    env,trigger=load('reversal/parity')['_isolated']()
    plan=type('Nominal',(),dict(amount=.60))()
    profile=dict(risk_mode=env['BALANCE'],capital=8.,capital_exact='8.00',budget=10.,funded=True,
                 equity=8.,cash=7.40,halt_policy='no_pause',armed=False,authorized=False,connected=False)
    limits=env['_profile'](profile)
    checks=0
    for sol in ('0.01','30','39.6039603960396','39.60396039603961','60','79.2',
                '79.2079207920792','79.20792079207921','100000'):
        profile['sol_price']=float(sol)
        q=F(sol)/1000
        left=floor(199999/q)-50000
        right=floor(200000/q)-50000
        for reserve in sorted({1,5000000,left,left+1,right,right+1}):
            if not 1<=reserve<=5000000:
                continue
            interval=m['window'](sol,reserve)
            rates={.995,1.,1.005}
            for bound in (600000/600001,1.,float(F(interval['lower'])) if interval else .995):
                rates.update((nextafter(bound,0.),bound,nextafter(bound,inf)))
            for numeric in sorted(rates):
                if not .995<=numeric<=1.005:
                    continue
                text=str(numeric)
                try:
                    first=env['_amount'](.60,profile,numeric)
                except env['Blocked'] as exc:
                    assert 'minimum ticket' in str(exc)
                    raw=None
                else:
                    refine=eval(trigger,env,dict(limits=limits,rent_for=True,plan=plan,
                                                 debit=first,usdc=numeric))
                    raw=env['_amount'](.60,profile,numeric,rent=reserve) if refine else first
                sized=m['size'](sol,text,reserve)
                assert sized['raw']==raw
                match=raw==600000
                if interval:
                    lower=F(interval['lower'])
                    inside=(F(text)>lower or (interval['include_lower'] and F(text)==lower))
                    assert (inside and F(text)<=F(interval['upper']))==match
                else:
                    assert not match
                admissible=m['compatible_reserves'](sol,text)
                assert bool(admissible and admissible[0]<=reserve<=admissible[1])==match
                checks+=1
    return checks


def build():
    pins()
    m=load('debit')
    counts={file:load(file)['tests'](m[fn]) for file,fn in (
        ('reversal/parity','size'),('reversal/reserve','compatible_reserves'),
        ('critic/proof','thresholds'),('critic/holds','audit'))}
    assert list(counts.values())==[16,16,26,49]
    counts['intervals']=intervals(m)
    examples=[]
    # Synthetic direct lot at an unchanged $1 common mark and six decimals.
    # Both nominal outputs and both minimums are in the same 3% band.
    out_buy,out_sale=[(n-1)*10000//9926+1 for n in (600000,610000)]
    assert [(out*9926+9999)//10000 for out in (out_buy,out_sale)]==[600000,610000]
    for price in ('0.995','0.999998','0.99999833333611','0.99999833333612',
                  '0.9999999999999999','1','1.0000000000000002','1.005'):
        r=F(price)
        assert 97*600000*r<=100*600000<=100*out_buy<=103*600000*r
        assert 97*600000<=100*610000*r<=100*out_sale*r<=103*600000
        x=m['audit'](600000,600000,600000,610000,price,True,'60')
        assert x['status']=='reference' and x['par']['risk_ok']
        assert x['mark']['risk_ok'] is (r==1)
        assert all(x[k] is None for k in ('setup','actual_fee','profit','eligibility'))
        assert x['verified_trades']==0 and x['live_authority'] is False
        assert Decimal(price)==Decimal(str(float(price)))
        examples.append(dict(rate=price,raw_target=x['quantity']['unconstrained_raw'],
                             need95=x['mark']['need95'],restore=x['mark']['restore'],
                             clears_610000=x['mark']['risk_ok'],
                             math_bounds_at_sol60=m['compatible_reserves']('60',price)))
    assert not m['audit'](600000,600000,600000,610000,'1',True,'79.21')['quantity']['match']
    assert m['audit'](600000,600000,600000,610000,'1',True)['quantity']['match'] is None
    assert m['audit'](600000,600000,600000,610000,'1',True,'30')['quantity']['match'] is True
    assert m['audit'](600000,600000,600000,610000,'1',True,'60')['quantity']['match'] is None
    return dict(synthetic=True,verified_trades=0,actual_market_pairs=0,live_authority=False,
                actual_fee=None,setup=None,eligibility=None,profit=None,tests=counts,
                sample=dict(input=600000,buy_out=out_buy,buy_min=600000,sell_in=600000,
                            sell_out=out_sale,sell_min=610000,bps=74,reference_micro_usd_each=20000),
                synthetic_marks=examples,
                ordinary=m['window']('30',5000000),
                cap_exception=m['window']('60',3283333),
                full_gate_limit=m['window']('79.2079207920792',1),
                broad_refusal=m['window']('79.21',1))


def release():
    return dict(files={n:digest(HERE/n) for n in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S verify.py')
    assert (HERE/'Release.json').read_bytes()==pack(release())
    assert (HERE/'Result.json').read_bytes()==pack(build())
    print('Verified staged 60-cent amount, rate intervals, reservation and 2-cent reference thresholds. No observations.')
