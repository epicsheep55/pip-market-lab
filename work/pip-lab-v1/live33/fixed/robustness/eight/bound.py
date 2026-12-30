"""Static Order feasibility in integer micro-USDC. No requests or transaction paths."""
import ast
from decimal import Decimal, localcontext
from fractions import Fraction as F
import json
from pathlib import Path
from types import SimpleNamespace as Record

HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
STAGE=FIX/"operator/trial03"
AMOUNTS=(400000,500000,600000)
ONE=1_000_000


def highest(n,bps=74):
    """Highest accepted raw minimum, given a reported integer slippage."""
    assert type(n) is int and 0<n<2**64 and type(bps) is int and 0<=bps<=75
    return n-(n*bps//10000)


def nominal_required(target):
    """Least nominal whose most favorable admitted 74-bp minimum reaches target."""
    return (target-1)*10000//9926+1


def floor_required(target):
    """Least nominal for a floor convention to reach target at these scale sizes."""
    return (target*10000+9925)//9926


def same_mark_ceiling(principal,buy_nominal):
    # Combine two independent upper bounds for one common reference mark.
    buy_min=highest(buy_nominal)
    sell_nominal=principal*10609*buy_min//(10000*buy_nominal)
    return buy_min,sell_nominal,highest(sell_nominal)


def require(condition,why):
    if not condition:
        raise ValueError(why)


def validators():
    env=dict(Intent=object, Candidate=object, Plan=object, D=Decimal, Decimal=Decimal,
             localcontext=localcontext, require=require, Unavailable=ValueError,
             number=lambda x,lo=0,hi=1e20:type(x) in (int,float) and lo<=x<=hi,
             _raw=int,_impact=lambda data:0,_route=lambda *args:None)
    # Only the numerical checks are used. Route, identity and impact are stipulated.
    for source,name in ((FIX/"routing/control/dispatcher.py","_order_measure"),
                        (STAGE/"live/admission.py","validate_route_price"),
                        (STAGE/"agents/proof.py","quoted_costs")):
        node,=[n for n in ast.parse(source.read_bytes()).body if getattr(n,"name","")==name]
        exec(compile(ast.Module([node],[]),str(source),"exec"),env)
    return env


def numerical(v,A,Q,q,U,V,reference,*,bps=74,rate=1.,gas=.02):
    for buy,x,y,z,src,dst in ((True,A,Q,q,"unit","target"),(False,q,U,V,"target","unit")):
        assert all(type(n) is int and 0<n<2**64 for n in (x,y,z))
        response=dict(router="metis",swapMode="ExactIn",inputMint=src,outputMint=dst,
                      inAmount=str(x),outAmount=str(y),otherAmountThreshold=str(z),slippageBps=bps)
        admitted, _ = v["_order_measure"](None,response,src,dst,x)
        assert admitted==z
        v["validate_route_price"](Record(buy=buy,raw=x,price=reference),0,z,y,reference,
                                  usdc=rate,checking_exit=not buy)
    return v["quoted_costs"](Record(entry_quote_raw=A,return_quote_raw=V,quote_usdc_price=rate),
                             Record(gas_usd=gas))


def static_and_movement():
    v=validators()
    # Reuse existing fee targets, eligibility and plan results, without new gas scenarios.
    prior=json.loads((FIX/"costs/closed/Result.json").read_bytes())["study"]
    plans=json.loads((FIX/"ideas/eight/lead/Result.json").read_bytes())
    assert prior["actual_fee_breakdown"] is None
    assert all(not s["pairs"] and s["amount"] not in (400000,600000) for s in prior["assigned_groups"])
    prior_cases={c["principal"]:c for c in prior["conditionals"]}
    results=[]
    for A,group in zip(AMOUNTS,("base","base","middle"),strict=True):
        plan=plans["cases"][group]["plans"]["fixed/reference" if A==500000 else "balance_no_pause/eight"]
        assert (plan["amount_raw"],plan["gas_micro"],plan["estimated_round_trip_ok"])==(A,20000,False)
        condition=prior_cases[A]
        assert all(condition[k] is None for k in ("minimum","held","actual_fee","recorded_plan_fee"))
        for terms in condition["reference_choices"]:
            g,T,H=[terms[k] for k in ("each","need95","restore")]
            assert T==A*95//100+2*g and H==A+2*g and T>A
            gross=highest(A)
            # Coarse 100-unit witness hits the upper bound with 74 on each leg.
            debit,net,charged=numerical(v,A,100,100,A,gross,A/(100*ONE),gas=g/ONE)
            assert (debit,net,charged)==(A,gross-2*g,2*g)
            # The request alone does not force a loss from guaranteed slippage.
            assert numerical(v,A,100,100,A,A,A/(100*ONE),bps=0,gas=0)[1]==A
            assert A*10609//10000 < H
            moves={}
            for name,target in (("recover95",T),("return_cash",H)):
                U=nominal_required(target)
                K=floor_required(target)
                assert highest(U-1)<target==highest(U)
                assert (K-1)*9926//10000<target<=K*9926//10000
                assert K==U+1
                moves[name]=dict(minimum=target, least_nominal=U, floor_convention_nominal=K,
                                 least_factor=str(F(U,A)),exact_lot_factor=str(F(U*10000,A*9926)),
                                 proportional_factor=str(F(target*10**8,A*9926**2)))
            # Adverse conversion can increase debit or decrease net only.
            for conversion in (.995,1.,1.005):
                ref=Record(entry_quote_raw=A,return_quote_raw=gross,quote_usdc_price=conversion)
                debit,net,fees=v["quoted_costs"](ref,Record(gas_usd=g/ONE))
                assert debit>=A and net<=gross-2*g and net < debit*Decimal(".95")
            results.append(dict(principal=A, allowance_each=g, static_max_before_costs=A,
                   static_max_minimum_if_74=gross, static_net_if_74=gross-2*g,
                   max_combined_cost_95_if_74=gross-95*A//100, missing_for_95_if_74=T-gross,
                   cap_setup_room=plans["entry_cap_micro"]-A-g, movements=moves))
    return results


def lot_witnesses():
    v=validators()
    A,T=400000,420000
    U=nominal_required(T)
    hits=0
    for Q in range(1,136):
        assert highest(Q)==Q
        # A common $0.411 total entry mark leaves strict room inside the 3% bands.
        debit,net,fees=numerical(v,A,Q,Q,U,T,.411/Q)
        assert debit==400000 and net==380000 and fees==40000
        hits+=1
    # For 136..270 the nominal lot loses one token raw unit. Largest ratio is 269/270.
    assert max((F(highest(Q),Q),Q) for Q in range(136,271))==(F(269,270),270)
    # For higher Q, k=floor(74Q/10000)>=2 gives k/Q>74k/[10000(k+1)]>=148/30000>1/270.
    assert F(148,30000)>F(1,270)
    q,b,c=same_mark_ceiling(A,270)
    assert (q,b,c)==(269,422788,419660)
    assert numerical(v,A,270,q,b,c,.4119999/270)[1]==379660
    for Q in range(136,10001):
        assert same_mark_ceiling(A,Q)[2]<=c
    assert same_mark_ceiling(A,2**64-1)[2]<=c
    assert same_mark_ceiling(A,135)[2]==421220 and same_mark_ceiling(A,136)[2]==418122
    # The maximum for small Q is attainable under only the numerical conditions.
    assert numerical(v,A,1,1,424360,421220,.412)[1]==381220
    # A different reported bps changes the result. This breaks the 135 test if
    # one assumes the requested bps alone fixes both returned thresholds.
    assert numerical(v,A,10000,10000,T,T,.0000411,bps=0)[1]==380000
    # Concrete exact 74-bp cases at larger amounts that meet 95% outside the static premise.
    for amount in (500000,600000):
        req=95*amount//100+40000
        assert numerical(v,amount,10000,9926,nominal_required(req),req,
                         1.02*amount/10**10)[1]==95*amount//100
    refused=0
    for args in [(A,136,136,U,T,.411/136),     # cannot preserve every token
                 (A,100,99,U,T,.411/100),      # exceeds the 75-bp effective limit
                 (A,100,100,U-1,T,.411/100),   # one nominal micro-unit short
                 (A,100,100,U,T+1,.411/100),   # too little reported loss
                 (A,100,100,U,T,.413/100)]:    # nominal buy beyond same-mark upper limit
        try:
            numerical(v,*args)
        except ValueError:
            refused+=1
    assert refused==5
    return dict(coarse_witnesses=hits,highest_coarse_minimum=421220,
                all_larger_maximum=dict(nominal_tokens=270, guaranteed_tokens=q,
                       reverse_nominal=b, reverse_minimum=c, gap_to_95=T-c),
                malformed_controls=refused,zero_bps_counterexample=True)


def lower_band_witnesses():
    # If the comparison applies both 3% lower checks at one mark, they multiply.
    # A third-party impact, route, eligibility or execution test is never assumed proved.
    v=validators()
    rows=[]
    for A in AMOUNTS:
        q=9700
        Q=nominal_required(q)
        V=A*9409//10000
        U=nominal_required(V)
        reference=A/10**10
        assert U<=A and U*Q < A*q
        assert numerical(v,A,Q,q,U,V,reference)[1]==V-40000
        for j,k in ((q-1,V),(q,V-1)):
            try:
                numerical(v,A,nominal_required(j),j,nominal_required(k),k,reference)
            except ValueError as exc:
                assert "outside the 3% limit" in str(exc)
            else:
                raise AssertionError("accepted a one-unit lower-band violation")
        rows.append(dict(principal=A,spent_tokens=q,nominal_tokens=Q,sell_nominal=U,sell_minimum=V))
    return rows

