"""Read-only synthetic accounting. No operator modules or data collectors run."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction as F
from runpy import run_path
import sys,json

HERE=Path(__file__).resolve().parent
OP=HERE.parents[1]/'operator'
OLD=HERE.parents[1]/'costs'


def pack(d):
    return (json.dumps(d,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def get(n):
    return run_path(str(HERE/(n+'.py')))


def sources():
    assert digest(HERE/'Frozen.json')=='ce1c24b816b3495b40cb0ab531955da23378de34cb1cbac0b8ef512e9857ab22'
    frozen=json.loads((HERE/'Frozen.json').read_bytes())
    assert frozen['plan']==digest(HERE/'Plan.md') and digest(OP/'trial02.json')==frozen['trial02']
    trial=json.loads((OP/'trial02.json').read_bytes())
    files=frozen['files']
    files['live/watch.py']='571f91593a89279cd3f601a83a85d1792fe28c1b296d2880ef0ae5966e33e172'
    for name,h in files.items():
        assert trial[name]==h==digest(OP/'trial02'/name),name
    split=OP/'split/Observed.json'
    assert digest(split)==frozen['split']
    public=json.loads(split.read_bytes())
    assert public['watch_only'] is True and public['cycle']==17764
    assert public['amount_raw']==820000 and public['status']=='unsupported route split'
    old={'watch':frozen['watch'],
         'reversal/size':'9dc5ceaa9338b1d33881678844a6c390bf6d8c80027e62065968b83d762e7042',
         'reversal/estimate':'85fac963150d6539cd20581af9d068c49f376cb3c2f64190a25109c75c63a287'}
    for key,h in old.items():
        assert digest(OLD/(key+'.py'))==h,key
    return {k:run_path(str(OLD/(k+'.py'))) for k in old}


def compatibility(m,prior,critic):
    watch=prior['watch']['assess']
    size=prior['reversal/size']['watch']
    fits=prior['reversal/estimate']['_fits']
    results=[]
    for p,g,depth,whales in ((500000,20000,40000,1),(500000,30000,100000,3),
                             (750000,20000,75000,2),(820000,20000,100000,3)):
        choice=size(828,g==20000,depth,whales)
        assert (choice['entry'],choice['gas'])==(p,g) and not fits(p,g)
        upper=m['upper'](p)
        par=m['quote'](p,upper,g,None)
        pair=dict(entry_quote_raw=p,tokens_quote_raw=1,reverse_input_raw=1,
                  return_quote_raw=upper,impact_pct='0.25')
        prev=watch(p,g,pair,verified=True,age_ms=12000,span_ms=12000)
        assert prev['need_back']==par['need95'] and prev['restore_before_rent']==par['restore']
        assert prev['fees_micro']==par['fees']==2*g
        assert (prev['verdict']=='meets_95')==par['meets']
        r={}
        for rate in ('0.995','1','1.005'):
            need,restore=critic['_oracle'](p,g,rate)
            terms=m['quote'](p,upper,g,rate)
            for x in (need-1,need,restore-1,restore):
                verdict=m['quote'](p,x,g,rate)
                assert verdict==dict(need95=need,restore=restore,meets=x>=need,fees=2*g)
            # Coarse one-token arithmetic edge, the spot scales with the rate.
            q=p*10609//10000
            lot=dict(size=p,bps=75,buy_out=1,buy_min=1,sell_in=1,sell_out=q,sell_min=upper)
            assert m['paired'](lot,g,rate,rate,F(rate)*F(103*p,100))==terms
            room,ok=m['capacity'](p,g,rate,None)
            assert ok is (None if p==500000 else False)
            r[rate]=dict(need95=need,restore=restore,entry_room=room,entry_fits=ok,
                         can_meet_at_upper=upper>=need,can_restore_at_upper=upper>=restore)
        # Tight par budget at the outer price limit. Both entry and exit
        # charges share the total. Locked setup is separate, with no refund.
        budget95=upper-p*95//100
        budget100=upper-p
        for pct,budget in ((95,budget95),(100,budget100)):
            assert (upper-budget)*100==p*pct
            assert (upper-budget-1)*100<p*pct
        results.append(dict(principal=p,estimate_per_leg=g,fees_both_legs=2*g,
                            plan_at_best_slip_meets=False,upper=upper,rates=r,
                            maximum_combined_charges_at_par_for_95=budget95,
                            maximum_combined_outlay_at_par_for_restore=budget100,
                            difference_to_par_cash_at_upper_before_setup=budget100-2*g))
    return results


def examples(m):
    rows=m['examples']()
    rows.update(json.loads((HERE/'Favorable.json').read_bytes()))
    assert [r['sell_min'] for r in rows.values()]==[492628,492529,515000,752500,819000]
    for name,row in rows.items():
        assert row['buy_min']==row['sell_in']
        if name=='flat_order':
            for side in ('buy','sell'):
                out,minimum=row[side+'_out'],row[side+'_min']
                assert 0<minimum<=out and minimum*10000>=out*9925
                assert abs(minimum*10000-out*9926)<10000
            assert not m['quote'](500000,row['sell_min'],20000,None)['meets']
            continue
        outcome=m['paired'](row,20000,'1','1',1)
        if name=='flat_build':
            assert not outcome['meets']
            continue
        back=row['sell_min']
        assert outcome['meets'] and outcome['need95']==back
        assert back-40000==row['size']*95//100
        # An extra percentage deduction here would create a false rejection.
        assert F(997,1000)*back-40000<row['size']*95//100
        smaller=dict(row,sell_out=row['sell_out']-1,sell_min=back-1)
        assert not m['paired'](smaller,20000,'1','1',1)['meets']
    return rows


def lot_witnesses(m):
    """For the larger ticket, keep units whole on the first leg too."""
    p=820000
    rows=[]
    for units in (1,133,134,252,253,266,267,1000000):
        # Choose the highest spot value allowed for this quoted buy lot.
        # This is a rational witness for the algebra, never a fetched rate.
        spot=F(p*103,100*units)
        tokens=m['minimum'](units,75)
        sale=(tokens*spot*103)//100
        back=m['minimum'](sale,75)
        fixture=dict(size=p,bps=75,buy_out=units,buy_min=tokens,
                     sell_in=tokens,sell_out=sale,sell_min=back)
        terms=m['paired'](fixture,20000,'1','1',spot)
        restored=back>=terms['restore']
        assert restored==(units<=133 or 253<=units<=266)
        rows.append(dict(quoted_buy_raw=units,minimum_tokens_raw=tokens,
                         return_minimum=back,restores_before_setup=restored))
    return rows


def build():
    prior=sources()
    m=get('model')
    c=get('critic/challenge')
    checks=dict(plan=get('reversal/plan')['tests'](),
                cap=get('reversal/cash')['tests'](m['capacity']),
                quote=c['tests'](m['quote']),
                ceiling=get('critic/ceiling')['tests'](m['upper']),
                monetary_pair=get('critic/paired')['tests'](m['paired'],m['examples']),
                third_size=get('reversal/seventyfive')['tests'](m['quote'],m['capacity']),
                precision=get('critic/precision')['tests'](m['upper'],m['paired']),
                independent_lots=get('reversal/lots')['tests']())
    assert list(checks.values())==[9,17,123,3,19,16,552,7]
    data=compatibility(m,prior,c)
    examples_out=examples(m)
    assert [r['difference_to_par_cash_at_upper_before_setup'] for r in data]==[-13528,-33528,-292,3414]
    # For every permitted USD rate the debit can only rise and credited proceeds
    # can only fall versus par. No deposit can improve the entry calculation.
    for row in data:
        par=row['rates']['1']
        assert not (par['entry_room']>=0 and par['can_restore_at_upper'])
        for v in row['rates'].values():
            assert v['need95']>=par['need95'] and v['restore']>=par['restore']
            assert v['entry_room']<=par['entry_room']
    return dict(conditions=data,examples_at_par=examples_out,synthetic=True,
                arithmetic_lots_820000=lot_witnesses(m),
                combined_cap_and_cash_restoration_possible=False,
                actual_costs=None,actual_deposit=None,actual_pair=None,
                live_authority=False,verified_trades=0,checks=checks)


FILES=('Owners.json','Plan.md','Handoffs.md','Frozen.json','Favorable.json','model.py',
       'verify.py','Review.md','Result.json','critic/challenge.py','critic/ceiling.py',
       'critic/paired.py','critic/precision.py','critic/Precision.md','reversal/cash.py',
       'reversal/plan.py','reversal/Source.md','reversal/seventyfive.py','reversal/lots.py')


def release():
    return dict(files={name:digest(HERE/name) for name in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S, no arguments')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    result=build()
    assert pack(result)==(HERE/'Result.json').read_bytes()
    print('PASS, synthetic reference conditions',len(result['conditions']),
          'checks',sum(result['checks'].values()),'verified trades',result['verified_trades'])
