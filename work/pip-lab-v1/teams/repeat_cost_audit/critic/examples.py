"""PIP-90 adversarial witnesses derived from the two plans. Synthetic inputs only."""
from decimal import Decimal as D, localcontext, ROUND_CEILING
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PLANS={'repeat_cost':'bec53a8de7a6fc2ef6f6cc582c590c76653b19b70727ce9f2c5ae44fbd9a7183',
       'direct_hour':'71ecfae5211dd9a15fc39d21349eeb7c5d649aa0a43283d62540be0c053b98c2'}
USD=D(10)**11
P=D('0.62')
BAL=D(8)
LAMPORT=D('61.29')/10**9
DUE=754475*LAMPORT
FEES={'low':5000,'reference':50000,'high':100000,'stress':100000}
ORDER=('JUP','RAY','PYTH')


def amount(x):
    v=x*USD
    if v!=int(v):
        raise ValueError('rounding')
    return int(v)


def fee(case):
    return LAMPORT*FEES[case]


def receipt(units,case):
    return D(units)*(D('.995') if case=='stress' else D(1))/10**6


def opening(deposit,case):
    return P+fee(case)+deposit


def feasible(cash,deposit,case):
    debit=opening(deposit,case)
    return debit<=min(D('.80'),cash/D(10),cash)


def score(units,deposit,case):
    return receipt(units,case)-fee(case)-opening(deposit,case)


def floor95(units,case):
    return receipt(units,case)-2*fee(case)>=D('.95')*P


def qualifies85(units,deposit,case):
    return min(D('.97')*P,receipt(units,case))-fee(case)>D('.85')*opening(deposit,case)


def chosen(immediate,seen,policy='once',case='reference'):
    result=None
    margin=None
    for key in ORDER:
        if key not in immediate:
            continue
        value=immediate[key]
        deposit=DUE if policy=='always' or (policy=='once' and key not in seen) else D(0)
        if not floor95(value,case) or not qualifies85(value,deposit,case):
            continue
        delta=score(value,deposit,case)
        if margin is None or margin<delta:
            result,margin=key,delta
    return result


def complete(lot,opening,immediate,later):
    # A deliberately simple hand-constructed set of already parsed receipt triples.
    # Each leg has (path, raw input, raw minimum, relative receipt milliseconds).
    if any(item is None for item in (opening,immediate,later)):
        return False
    return (all(leg[0]=='direct' and leg[2]>0 for leg in (opening,immediate,later))
            and opening[1]==620000 and lot==opening[2]==immediate[1]==later[1]
            and 0<=immediate[3]-opening[3]<=20000 and 3510000<=later[3]-opening[3]<=3690000)


def examples():
    thresholds={}
    for case in FEES:
        hurdle=(D('.95')*P+2*fee(case))/receipt(1,case)
        smallest=int(hurdle.to_integral_value(rounding=ROUND_CEILING))
        assert floor95(smallest,case) and not floor95(smallest-1,case)
        assert qualifies85(smallest,DUE,case)
        # Both terms in the minimum are nondecreasing in the reverse minimum.
        # A smaller deposit decreases the right-hand side. This is the hardest test.
        thresholds[case]=smallest
    assert thresholds==dict(reference=595129,low=589613,high=601258,stress=604280)
    assert chosen(dict(PYTH=600000,RAY=600000,JUP=600000),set())=='JUP'
    assert chosen(dict(PYTH=600000,RAY=600000),set())=='RAY'
    assert chosen(dict(RAY=595128),set()) is None
    assert chosen(dict(RAY=595129),set())=='RAY'
    assert score(595129,DUE,'reference')<0
    current=dict(JUP=600000,RAY=646241)
    selected={mode:chosen(current,{'JUP'},mode) for mode in ('existing','once','always')}
    assert selected==dict(existing='RAY',once='JUP',always='RAY')
    delta=score(600000,0,'reference')-score(646241,DUE,'reference')
    assert amount(delta)==77275 and chosen(dict(JUP=600000,RAY=646242),{'JUP'})=='RAY'
    # The first two actual entries both fit. Third entry can fit once but fails always.
    a=b=BAL
    for turn in (1,2):
        charge=DUE if turn==1 else 0
        assert feasible(a,charge,'reference') and feasible(b,DUE,'reference')
        a+=score(10000,charge,'reference')
        b+=score(10000,DUE,'reference')
    assert feasible(a,0,'reference') and not feasible(b,DUE,'reference')
    assert a==D('6.72150022725') and b==D('6.67525845450')
    boundary=10*opening(DUE,'reference')
    assert feasible(boundary,DUE,'reference') and not feasible(boundary-D(1)/USD,DUE,'reference')
    # Hold evidence is a different counterfactual even after an earlier missing sale.
    original=120003
    lot=('direct',620000,original,0)
    back=('direct',original,500000,20000)
    sale=('direct',original,700000,3690000)
    assert complete(original,lot,back,sale) and not floor95(back[2],'reference')
    assert not complete(original+1,lot,back,sale)
    assert not complete(original,lot,None,sale)
    assert not complete(original,lot,back,None)
    assert not complete(original,lot,back,('bridge',original,700000,3690000))
    assert not complete(original,lot,back,('direct',original+1,700000,3690000))
    assert not complete(original,lot,back,('direct',original,700000,3690001))
    assert not complete(original,lot,back,('direct',original,700000,3509999))
    assert complete(original,lot,('direct',original,500000,0),('direct',original,700000,3510000))
    assert not complete(original,lot,('direct',original,500000,20001),sale)
    hold=BAL+score(sale[2],DUE,'reference')
    assert hold==D('8.02762922725')
    unresolved=BAL-opening(DUE,'reference')
    assert unresolved==D('7.33069372725')
    # Removing a positive gross movement can deepen an already negative net.
    original_net=score(630000,DUE,'reference')
    net_less_best=original_net-(receipt(630000,'reference')-P)
    assert net_less_best==-2*fee('reference')-DUE<original_net<0
    assert receipt(623000,'stress')<P<receipt(624000,'stress')
    # A one-unit drop at the adjacent threshold changes which trade is eligible.
    return dict(units='USD multiplied by 100000000000 unless labeled raw',inputs=PLANS,
                synthetic_only=True,entry_floor95_raw=thresholds,
                opening85_implied_by_floor95=True,policy_choices=selected,
                once_margin_over_runner_up=amount(delta),
                third_opening=dict(once_cash=amount(a),always_cash=amount(b),
                                   minimum_cash_new=amount(boundary),once_fits=True,always_fits=False),
                missing_first_sale=dict(free_cash=amount(unresolved),closing=None,hold=amount(hold),
                                        buys=1,sales=0,frozen_in_five=4,frozen_in_ten=9),
                delete_positive_gross=dict(net=amount(original_net),without_best=amount(net_less_best)))


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated
            and sys.dont_write_bytecode):
        raise SystemExit('Run Python 3.12 -I -B -S with checks on')
    for folder,pin in PLANS.items():
        assert sha256((LAB/folder/'Plan.md').read_bytes()).hexdigest()==pin
    with localcontext() as context:
        context.prec=48
        content=examples()
    content['program']=sha256(Path(__file__).read_bytes()).hexdigest()
    payload=(json.dumps(content,sort_keys=True,indent=2)+'\n').encode('ascii')
    output=HERE/'Witnesses.json'
    if not output.exists():
        with output.open('xb') as sink:
            sink.write(payload)
    assert payload==output.read_bytes()
    print(sha256(payload).hexdigest())
