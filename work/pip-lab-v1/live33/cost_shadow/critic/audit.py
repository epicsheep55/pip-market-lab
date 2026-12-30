"""Exact synthetic 50-cent arithmetic only. No extraction, freshness or eligibility."""
from decimal import Decimal as D
from fractions import Fraction as F

NAMES='debit gross leg fees after_fees rent_usd initial prefund after_setup loss_before_rent loss_now loss_if_recovered'.split()
MODES=('fixed_2c','fixed_3c','cap_50k')
PRICES=tuple(map(D,('25','50','59','60','61.29','100','150','200','250','400','600')))
RENTS=(0,754475,767350,1508950,1521825,5000000,None)


def reference(price,mode,rent,returned,rate):
    # Work in exact dollar fractions. All entry quotes start at 500,000 atoms.
    debit=F(1,2)*max(1,F(rate))
    gross=None if returned is None else F(returned,10**6)*min(1,F(rate))
    if mode=='cap_50k':
        leg=None
        if price is not None:
            # 50k lamports per action measured in 0.0001-dollar quanta.
            n=F(price)/2
            leg=F((n.numerator+n.denominator-1)//n.denominator,10000)
    else:
        leg={'fixed_2c':F(2,100),'fixed_3c':F(3,100)}[mode]
    fees=None if leg is None else 2*leg
    setup=None
    if rent==0:
        setup=F(0)
    elif rent is not None and price is not None:
        setup=F(price)*F(rent,10**9)
    initial=prefund=after=net=before=now=conditional=None
    if fees is not None:
        if setup is not None:
            initial=debit+setup+leg
            prefund=initial+leg
        if gross is not None:
            after=gross-fees
            before=debit-after
            if setup is not None:
                # Reconcile from the two cash movements, with one contingent release.
                now=prefund-gross
                net=debit-now
                conditional=now-setup
    return dict(zip(NAMES,(debit,gross,leg,fees,after,setup,initial,prefund,net,
                           before,now,conditional),strict=True))


def audit(scenario):
    """Return summary counts after exact comparisons. Raise for mismatches."""
    n=errors=0
    def check(price,mode,rent,returned=500000,rate=D('1'),default=False):
        nonlocal n
        params=price,mode,rent,returned,rate
        target=reference(*params)
        seen=scenario(*params[:3]) if default else scenario(*params)
        assert isinstance(seen,dict) and seen.keys()==target.keys(),('fields',params)
        for key,want in target.items():
            actual=seen[key]
            if want is None:
                assert actual is None,('expected None',params,key,actual)
            else:
                assert type(actual) is D and actual.is_finite(),('invalid amount',params,key,actual)
                assert F(actual)==want,('wrong amount',params,key,actual,str(want))
        n+=1
        return seen
    for mode in MODES:
        for price in (*PRICES,None):
            for rent in RENTS:
                check(price,mode,rent,default=True)
                check(price,mode,rent,478931,D('.9987'))
                check(price,mode,rent,478931,D('1.0013'))
                check(price,mode,rent,None)
        for p,value,rate in [('.01',1,'.995'),('100000',2**64-1,'1.005')]:
            check(D(p),mode,5000000,value,D(rate))
    # Per-leg ceilings differ from rounding the combined amount.
    for p,expected in [('25','.0013'),('59','.0030'),('60','.0030'),('60.0001','.0031'),
                       ('61.29','.0031'),('400','.0200'),('600','.0300')]:
        result=check(D(p),'cap_50k',0)
        assert F(result['fees'])==2*F(expected) and F(result['leg'])==F(expected)
    for fixed,at in [('fixed_2c',400),('fixed_3c',600)]:
        for delta in [D('-2'),D(0),D('.0001')]:
            p=D(at)+delta
            one=check(p,'cap_50k',754475)
            two=check(p,fixed,754475)
            diff=F(one['fees'])-F(two['fees'])
            assert (diff>0)-(diff<0)==(delta>0)-(delta<0)
    for mode in MODES:
        a,b,c=(check(D('61.29'),mode,k) for k in (0,754475,1508950))
        assert F(c['rent_usd'])==2*F(b['rent_usd'])
        assert F(c['initial'])-F(a['initial'])==F(c['rent_usd'])
        assert F(c['prefund'])-F(c['initial'])==F(c['leg'])
        assert F(c['loss_now'])-F(c['loss_if_recovered'])==F(c['rent_usd'])
    # Non-null malformed input is never treated as missing, even for a fixed leg.
    bad=[
        [True,False,25,25.0,'25',D('NaN'),D('sNaN'),D('Infinity'),D('-.1'),
         D('0'),D('.009999'),D('100000.0001')],
        [True,None,'FIXED_2C','stacked','',[]],
        [False,True,-1,5000001,D(0),0.0,'0'],
        [True,False,0,-1,2**64,D(1),1.0,'500000'],
        [True,False,1,1.0,'1',None,D('NaN'),D('sNaN'),D('Infinity'),D('.994999'),D('1.005001')],
    ]
    for i,values in enumerate(bad):
        for value in values:
            args=[D('61.29'),'fixed_2c',0,500000,D(1)]
            args[i]=value
            try:
                scenario(*args)
            except ValueError:
                errors+=1
            else:
                raise AssertionError(('malformed argument accepted',i,repr(value)))
    return dict(synthetic=True,valid=n,fields=n*len(NAMES),invalid=errors,modes=list(MODES),
                prices=[str(v) for v in PRICES]+[None],deposits=list(RENTS),
                scope='Per-side ceilings, paid-once deposit, conditional recovery and missingness. Freshness is upstream.')
