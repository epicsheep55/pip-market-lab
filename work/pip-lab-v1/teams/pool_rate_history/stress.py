"""Check recorded payments with integer rational arithmetic, independently of verify.evaluate."""
import json, math, runpy, sys
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
v = runpy.run_path(str(HERE/'verify.py'))
sha, encode = v['sha'], v['encode']
fee, basis, label, compatible = (v[k] for k in ('fee', 'basis', 'label', 'compatible'))
HIST = (HERE/'Historical.json').read_bytes()
assert sha(HIST)=='cb8effa68e3c71eaf782b40641c1134b9c7c20f87b0a90f3b4d466ef4f1af877'
receipt = json.loads(HIST)
assert sha((HERE/'verify.py').read_bytes()) == receipt['checker']


def expect(n, vector):
    return tuple(math.ceil(Fraction(n*r, 10_000)) for r in vector)


def fixtures():
    controls = Counter()
    for r,expected in ((0,'below_25'),(24,'below_25'),(25,'25_to_29'),(29,'25_to_29'),
                       (30,'30_to_125'),(125,'30_to_125'),(126,'above_125'),
                       (None,'missing'),(-1,'invalid'),(True,'invalid'),(3.0,'invalid')):
        assert label((0,r,0,0))==expected
        controls['rate_boundary']+=1
    assert label((7,6,6,6))=='25_to_29'
    controls['rate_boundary']+=1
    for vector in ((0,0,0,0),(5,0,0,0),(25,25,50,0),(31,2,60,0),(1,4,70,50)):
        for s in [*range(1251),*range(9975,10026),2**54+533,2**64-1]:
            u=math.floor(Fraction(s,1)/(1+Fraction(sum(vector),10_000)))
            paid=expect(u,vector)
            assert tuple(fee(u,r) for r in vector)==paid
            assert basis(s,vector)==(u,min(u,s-sum(paid)))
            assert compatible(vector,paid)
            controls['rational_provisional_basis']+=1
    for vector in ((25,25,50,0),(10,20,35,60),(0,0,0,0),(0,0,50,10)):
        # Enumerate all bases capable of producing 0..3 on the fastest-rising component.
        bound = 30_000//max(vector) if max(vector) else 0
        possible={expect(s,vector) for s in range(bound+1)}
        for paid in product(range(4),repeat=4):
            assert compatible(vector,paid)==(paid in possible)
            controls['common_basis_bruteforce']+=1
    def test(kind,rates,paid,q,a,u,w,x=1000,y=1000):
        r=SimpleNamespace(r1_exact=x,r2_exact=y,r3_exact=0,token_amount_exact=a,
                          quote_amount_exact=q,user_quote_amount=u,quote_with_lp_fee=w)
        return v['evaluate'](kind,r,rates,paid)
    g,b,off,c=test('input_buy',(25,25,50,0),(2,2,3,0),406,284,399,401)
    assert (g,b,off)==(399,401,0) and c['arithmetic_match'] and c['final_basis_mismatch']
    g,b,off,c=test('input_buy',(100,0,0,0),(1,0,0,0),102,90,100,101)
    assert (g,b,off)==(100,100,1) and c['arithmetic_match'] and not c['exact_spend']
    g,b,off,c=test('sale',(25,25,50,0),(0,0,0,0),0,1,0,0,x=100,y=1)
    assert (g,b,off)==(0,0,0) and c['arithmetic_match'] and c['zero_gross']
    g,b,off,c=test('output_buy',(25,25,50,0),(1,1,0,0),2,1,4,3,x=100,y=100)
    assert (g,b,off)==(2,2,0) and not c['arithmetic_match'] and c['no_common_ceiling_basis']
    controls['specific_cases']=4
    for a,u,w in ((283,399,401),(284,399,402),(284,397,399)):
        try:test('input_buy',(25,25,50,0),(2,2,3,0),406,a,u,w)
        except AssertionError:controls['invalid_reserve_lp_or_residual']+=1
        else:raise AssertionError('inconsistent payment survived')
    return controls


def contrast():
    quote,reader=v['validated']()
    coverage=Counter()
    components=defaultdict(Counter)
    wrong=Counter()
    below=defaultdict(Counter)
    pools=defaultdict(set)
    histograms=defaultdict(Counter)
    pools_narrow=set()
    counter=Counter()
    for t,d in v['linked'](reader,coverage):
        if t.venue!='pumpswap' or t.migration_pool!=True:continue
        assert t.mint and t.pool and t.mint==t.pool_base_mint and t.pool_quote_mint==quote
        assert d.r1_exact>0 and d.r2_exact>0 and d.r2_exact+d.r3_exact>0
        rates=d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps
        paid=d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback
        assert all(type(r) is int and r>=0 for r in rates+paid)
        band=sum(rates)
        is_input=d.instruction in {'buy_exact_quote_in','buy_exact_quote_in_v2','multi_hop_swap'}
        gross=d.user_quote_amount if is_input else d.quote_amount_exact
        q=d.quote_amount_exact
        basis_amount=math.floor(Fraction(q*10_000,10_000+band)) if is_input else q
        target=expect(basis_amount,rates)
        expected_gross=min(basis_amount,q-sum(target)) if is_input else q
        differences=[]
        for name,rate,p,a in zip(('lp','protocol','creator','cashback'),rates,paid,target,strict=True):
            bucket=components[name]
            bucket['positive_rate']+=int(rate>0)
            bucket['positive_recorded']+=int(p>0)
            bucket['positive_rate_zero_recorded']+=int(rate>0 and not p)
            bucket['zero_rate_positive_recorded']+=int(not rate and p>0)
            bucket['recorded_lamports']+=p
            bucket['checked_minus_recorded_lamports']+=a-p
            bucket['different']+=int(a!=p)
            if a!=p:differences.append(name)
        if differences:wrong['+'.join(differences)]+=1
        # Count the intersection explicitly. Component agreement alone would include 63 residuals.
        balance=abs(d.user_quote_amount-q)==sum(paid)
        passed=(target==paid and expected_gross==gross and balance and gross>0 and not t.multi_hop)
        histograms['broad'][str(band)]+=1
        if passed:
            histograms['narrow'][str(band)]+=1
            pools_narrow.add(t.pool)
        if band<25:
            k=str(band)
            pools[k].add(t.pool)
            below[k]['broad']+=1
            below[k]['narrow']+=int(passed)
            below[k]['any_positive_payment']+=int(any(paid))
            below[k]['positive_gross']+=int(gross>0)
            below[k]['multiple_hops']+=int(t.multi_hop)
            for name,p in zip(('lp','protocol','creator','cashback'),paid,strict=True):
                below[k][name+'_positive']+=int(p>0)
            if passed:pools[k+'_narrow'].add(t.pool)
        if passed:
            observed=10_000*sum(paid)
            counter['realized_above_125']+=int(observed>125*gross)
            counter['realized_below_25']+=int(observed<25*gross)
            counter['realized_exact_nominal']+=int(observed==band*gross)
    for name,histogram in histograms.items():
        pop=receipt['populations'][name]
        assert histogram==pop['totals']
        assert histogram.total()==pop['rated']==pop['rows']
        assert min(map(int,histogram))==pop['minimum']
        assert max(map(int,histogram))==pop['maximum']
        assert len(histogram)==pop['distinct_totals']
        bounds=((-1,24),(25,29),(30,125),(126,float('inf')))
        for key,(low,high) in zip(('below_25','25_to_29','30_to_125','above_125'),bounds,strict=True):
            assert sum(num for rate,num in histogram.items() if low<=int(rate)<=high)==pop['bands'][key]
    assert sum(map(Counter,receipt['partition_totals'].values()),Counter())==histograms['broad']
    assert {k:item['recorded_lamports'] for k,item in components.items()}==receipt['populations']['broad']['recorded_lamports']
    return dict(vector_disagreement=wrong,component_counts_broad=components,below_25_by_total=below,
                unique_pools_below_25={k:len(s) for k,s in pools.items()},narrow_pools=len(pools_narrow),
                narrow_component_sum_divided_by_gross=counter,all_histograms_reproduced=True)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'],['--fixtures'])
    cases=fixtures()
    print(dict(cases))
    if sys.argv[1:]==['--fixtures']:sys.exit(0)
    obs=contrast()
    blob=encode(dict(controls=cases,challenge=obs,base_receipt=sha(HIST),checker=sha(Path(__file__).read_bytes())))
    target=HERE/'Checks.json'
    if sys.argv[1:]:
        with target.open('xb') as out:out.write(blob)
    assert target.read_bytes()==blob
    print(sha(blob))
