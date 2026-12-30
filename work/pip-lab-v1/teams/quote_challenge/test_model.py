"""Synthetic receipts for accounting identities. No scanner data or application execution."""
from dataclasses import replace
from decimal import Decimal, localcontext, ROUND_CEILING
from fractions import Fraction as F
import hashlib,itertools,json,sys
from pathlib import Path
from model import Sample,assess,UNSPECIFIED

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
FROZEN=ROOT/'work/pip-lab-v1/teams/gate_causes/Frozen.json'
PIN='088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785'
TEXT=('outputs/crypto_consensus/data/entry_quotes.py',
      'outputs/crypto_consensus/data/route_preview.py',
      'outputs/crypto_consensus/agents/proof.py',
      'outputs/crypto_consensus/core/pipeline.py',
      'work/pip-lab-v1/teams/gate_causes/classifier.py',
      'work/pip-lab-v1/visits/review.py')

def require(ok,label):
    if not ok: raise ValueError(label)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def manifest():
    require(digest(FROZEN)==PIN,'evidence pin')
    pins=json.loads(FROZEN.read_bytes())['design']['sources']
    checked={}
    for filename in TEXT:
        h=digest(ROOT/filename)
        require(h==pins[filename],filename)
        checked[filename]=h
    return checked

def serial(value):
    if isinstance(value,F):
        with localcontext(prec=100):
            return format(Decimal(value.numerator)/Decimal(value.denominator),'f')
    raise TypeError

def example(raw,units,ticket=800000,network=.0031,rate=1.0):
    return Sample(2,1902,1905,1911,ticket,units,raw,ticket/1_000_000,network,rate)

def checks():
    old=Sample(1,1000,1003,1005,620000,100,613000,.62,.0031,1.0)
    new=example(700000,80)
    dates=(900,1200)
    tests=[]
    cases={}
    def test(ok,label):
        require(ok,label)
        tests.append(label)
    def case(name,b=new,a=old,setup=None):
        data=assess(a,b,setup,dates)
        cases[name]=dict(original_units=a.minimum_units,later_input_units=b.minimum_units,
                         original_debit_raw=a.principal,later_hypothetical_debit_raw=b.principal,
                         later_return_minimum_raw=b.minimum_return,setup_microdollars=setup,
                         original_gas=a.gas,later_gas=b.gas,original_rate=a.rate,later_rate=b.rate,
                         result=data)
        return data
    v=case('smaller_recovers_all_before_setup')
    test(v['raw_leftover_minimum']==20 and v['category']=='smaller_than_minimum','residual')
    test(v['before_setup']==73800 and v['after_setup'] is None,'unknown deposits kept separate')
    test(v['same_ticket'] is False and v['minimum_quote_comparison']=='above','use original debit despite changed ticket')
    test(v['requests_elapsed']==905 and v['after_record_elapsed']==900,'request clocks')
    v=case('smaller_recovers_all_after_one_illustrative_lock',setup=(46242,0))
    test(v['after_setup']==27558 and v['required_after_setup']['first_surplus']==672443,'first-use deposit')
    v=case('smaller_fails_after_two_illustrative_locks',setup=(46242,46242))
    test(v['after_setup']==-18684 and v['setup_comparison']=='below','second cost')
    v=case('same_ticket_different_units',example(610000,80,620000))
    test(v['same_ticket'] and v['category']=='smaller_than_minimum','same input is not same output')
    v=case('larger_rejected',example(780000,150))
    test(v['extra_units_required']==50 and v['before_setup'] is None,'missing units')
    v=case('exact_break_even',example(626200,100),setup=(0,0))
    test(v['category']=='minimum_match' and v['minimum_quote_comparison']=='equal' and v['after_setup']==0,'zero is not profit')
    test(v['required_before_setup']==dict(first_cover=626200,first_surplus=626201),'strictly positive raw threshold')
    test(case('exact_one_unit_over',example(626201,100))['before_setup']==1,'positive micro')
    test(case('exact_one_unit_short',example(626199,100))['before_setup']==-1,'negative micro')
    v=case('nominal_gain_erased_by_network',example(624000,100))
    test(v['before_setup']==-2200,'subtract both network legs')
    v=case('different_fee_estimates',example(628000,100,network=.0062))
    test(v['before_setup']==-1300 and 628000-620000-6200==1800,'separate fee dates')
    v=case('rate_reversal',example(629000,100,rate=.995),replace(old,rate=1.005))
    test(v['before_setup']==-3445,'the two applicable rates')
    test(case('par_false_gain',example(629000,100))['before_setup']==2800,'nominal par sign')
    test(case('no_favorable_fx',example(626200,100,rate=1.005),replace(old,rate=.995))['before_setup']==0,'one-sided rate rule')
    v=case('explicit_generic_rate',example(626200,100,rate=None),replace(old,rate=None))
    test(v['presettlement_rate']==v['return_rate']=='explicit_par_proxy' and v['before_setup']==0,'explicit par estimate')
    v=case('tiny_leftover',example(625000,99))
    test(v['raw_leftover_minimum']==1 and v['before_setup']==-1200,'one atom never priced by assumption')
    v=case('sub_micro_fee',example(626129,100,network=.0030645),replace(old,gas=.0030645))
    test(v['before_setup']==0,'no per-leg truncation')
    v=case('accidental_cross_date_false_gain',example(760000,70,network=.004),replace(old,gas=.003))
    test(v['before_setup']==133000,'no later imaginary purchase charged')
    test(assess(old,new)==assess(replace(old,stored_approval=True),replace(new,stored_approval=True)),'approval label invariant')
    test(assess(old,new)==assess(old,replace(new,principal=620000,plan_amount=.62))|dict(same_ticket=False),'later principal invariant')
    test(assess(old,new)==assess(replace(old,minimum_return=1),new),'old immediate sale excluded')
    # Zero or unknown quantities cannot be turned into economic measurements.
    malformed=[
        ('missing_review',None),
        ('incomplete_quote',replace(new,status='not_verified')),
        ('incomplete_quote',replace(new,complete=1)),
        ('market_binding',replace(new,bound=('asset_A','wrong'))),
        ('market_binding',replace(new,market=('asset_A','pool_A','','exchange_A','program_A'))),
        ('market_changed',replace(new,market=(*new.market[:4],'other_program'))),
        ('units_changed',replace(new,decimals=9)),
        ('units',replace(new,decimals=True)),
        ('cycle',replace(new,cycle=True)),
        ('raw_amount',replace(new,minimum_units=0)),
        ('raw_amount',replace(new,minimum_units=2**64)),
        ('raw_amount',replace(new,minimum_units=80.0)),
        ('raw_amount',replace(new,minimum_return=None)),
        ('raw_amount',replace(new,minimum_return=True)),
        ('plan',replace(new,plan_amount=.81)),
        ('leg_timing',replace(new,buy=1906)),
        ('leg_timing',replace(new,buy=1892)),
        ('leg_timing',replace(new,record=1904)),
        ('age_at_record',replace(new,record=1962.001)),
        ('timestamp',replace(new,buy=float('nan'))),
        ('impact_input',replace(new,impact=float('inf'))),
        ('impact_over_one_percent',replace(new,impact=1.001)),
        ('not_later',replace(new,cycle=1)),
        ('not_later',replace(new,buy=1005,sell=1008,record=1010)),
        ('outside_elapsed',replace(new,buy=2202,sell=2205,record=2208)),
        ('outside_elapsed',replace(new,buy=1900,sell=1904,record=1910)),
        ('rate_input',replace(new,rate=UNSPECIFIED)),
        ('rate_input',replace(new,rate=.99499)),
        ('network_estimate',replace(new,gas=None)),
        ('network_estimate',replace(new,gas=-.001)),
        ('network_estimate',replace(new,gas=.100001)),
    ]
    for i,(label,value) in enumerate(malformed):
        result=assess(old,value,None,dates)
        test(result['issue']==label and result['before_setup'] is None and result['after_setup'] is None,f'reject {i} {label}')
    test(assess(old,new,(-1,0))['issue']=='setup_estimate','no negative setup financing')
    test(assess(old,replace(new,buy=1893,record=1953))['issue'] is None,'inclusive 12 and 60 seconds')
    test(assess(old,replace(new,impact=1))['issue'] is None,'one percent inclusive')
    test(assess(old,replace(new,buy=2199,sell=2204.99,record=2205),None,dates)['issue'] is None,'just under upper elapsed bound')
    # Counterexamples use known positive reserves in a hypothetical, fee-free pool.
    # A later screening quote alone supplies neither reserves nor another size's output.
    counter=[]
    for reserves,q in [(1147500,80),(1300000,150),(1147500,150)]:
        amount=lambda z: reserves*z//(100+z)
        observed=amount(q)
        extrapolation=observed*100//q
        correct=amount(100)
        threshold=626200
        test((extrapolation>threshold)!=(correct>threshold) if (reserves,q)!=(1147500,150)
             else observed>threshold and correct<threshold,f'nonlinear quantity {reserves} {q}')
        counter.append(dict(token_reserve=100,stable_reserve=reserves,quoted_units=q,held_minimum=100,
                            quote=observed,scaled_estimate=extrapolation,fixture_only_actual_100=correct,
                            required=threshold))
    return old,new,tests,cases,counter

def alternate(old,new):
    # Independent direct Decimal calculation cross-checks the rational calculation.
    count=0
    with localcontext(prec=90):
        D=lambda n: Decimal(str(n))
        for r0,r1,f0,f1,q,d in itertools.product([.995,1,1.005],[.995,1,1.005],[0,.0030645,.0062],[0,.0031,.0030645],
                                                  [80,100,101],[0,46242]):
            debit=D(620000)*max(D(1),D(r0))+(D(f0)+D(f1))*1_000_000+d
            conversion=min(D(1),D(r1))
            required=debit/conversion
            first=int(required.to_integral_value(rounding=ROUND_CEILING))
            positive=int(required)+1
            for raw in [first-1,first,positive,positive+1]:
                observed=assess(replace(old,rate=r0,gas=f0),
                           replace(new,minimum_units=q,minimum_return=raw,rate=r1,gas=f1),(d,0))
                if q<=100:
                    require(observed['required_after_setup']==dict(first_cover=first,first_surplus=positive),'integer threshold')
                    require(F(raw*conversion-debit)==observed['after_setup'],'independent arithmetic')
                    require((raw>=first)==(observed['after_setup']>=0) and (raw>=positive)==(observed['after_setup']>0),'crossing')
                else: require(observed['after_setup'] is None,'inventory shortfall')
                count+=1
    return count

def run():
    source=manifest()
    old,new,tests,cases,counter=checks()
    return dict(sources=source,code_sha256={n:digest(HERE/n) for n in ('model.py','test_model.py')},
                synthetic_only=True,market_observations=0,order_authority=False,monetary_unit='millionths of USD unless rate or gas in dollars',
                simulated_examples=cases,nonlinear_counterexamples=counter,assertions=tests,
                decimal_checks_with_repeated_boundary_points=alternate(old,new))

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.argv[1:] in (['record'],['verify']),'Python 3.12 and record/verify required')
    obj=run()
    path=HERE/'Proof.json'
    data=(json.dumps(obj,sort_keys=True,indent=2,default=serial,allow_nan=False)+'\n').encode()
    if sys.argv[1]=='record':
        with path.open('xb') as f: f.write(data)
    require(path.read_bytes()==data,'replay changed')
    print(len(obj['assertions']),len(obj['simulated_examples']),obj['decimal_checks_with_repeated_boundary_points'],digest(path))
