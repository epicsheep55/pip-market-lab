"""Pure, invented fixtures for the minimum-lot paper calculator."""
from small_lot_locked import *
from decimal import localcontext
from itertools import product

def expect_error(f,*args):
    try:f(*args)
    except (ValueError,ArithmeticError):return
    raise AssertionError('expected rejection')

def decimal_proof():
    """Use integer scaling and a 96-digit decimal expression as a second path."""
    count=0
    with localcontext()as ctx:
        ctx.prec=96
        for f,d in product(FEE_CHOICES,RESERVES):
            t=terms(f,d)
            u=Decimal('0.06129')
            p=Decimal('620000')
            debit=p+(f+d)*u
            total=p+(2*f+d)*u
            assert t['opening_micro']==debit
            assert t['all_in']==total
            assert t['prior_screen_micro']==Decimal('729514.5')
            # The lower transaction-fee sensitivity retains a 50k screen reserve.
            exits=set()
            for b in [t['resale95_min'],t['first_positive_receipt'],t['nonnegative_receipt'],
                      floor(t['stop85_basis']),601400]:
                exits.update([b+delta for delta in (-1,0,1)])
            for y in sorted(exits):
                firm=use_case(f,d,y,y)
                assert firm['resale95']==(y-(f+50000)*u>=p*Decimal('.95'))
                assert firm['stop85_upper_allows']==(min(Decimal(y),p*Decimal('.97'))-50000*u>debit*Decimal('.85'))
                assert firm['now_micro']==firm['late_micro']==Decimal(y)-total
                assert firm['screen']==(t['immediate_min_for_both'] is not None and y>=t['immediate_min_for_both'])
                assert (firm['late_micro']>0)==(y>=t['first_positive_receipt'])
                count+=1
            if d in (1521825,1508950):
                assert t['stop85_min']is None and not use_case(f,d,10**12)['screen']
            else:
                assert t['immediate_min_for_both']==(592371 if f==5000 else 595129)
            for y in [t['first_positive_receipt'],t['resale95_min']]:
                a=expected_bounds(y)
                for x in range(a['any_accepted_minimum_can_reach']-2,a['every_accepted_minimum_reaches']+3):
                    lo,hi=accepted_interval(x)
                    assert (lo>=y)==(x>=a['every_accepted_minimum_reaches'])
                    assert (hi>=y)==(x>=a['any_accepted_minimum_can_reach'])
                    count+=1
    return count

def exact_test():
    tested=0
    for x in [*range(1,20011),620000,630797,630798,20000001,2**53+1,2**64-1]:
        lo,hi=accepted_interval(x)
        for y in range(max(1,lo-2),hi+3):
            expected=0<y<=x and abs(5000*y-4963*x)<=5000 and 400*y>=397*x
            assert expected==(lo<=y<=hi)
            tested+=1
    assert accepted_interval(20001)==(19852,19853)
    assert accepted_interval(630797)==(626129,626130)
    assert use_case(50000,0,626129,626130)['late_micro']==1
    assert use_case(50000,0,626129)['now_micro']==0
    assert not use_case(50000,0,595128)['screen'] and use_case(50000,0,595129)['screen']
    for z in [0,-1,1.0,True,'25',None]:
        expect_error(accepted_interval,z)
    return tested

def vector(i=0):
    def quote(leg,s,e,amount,output):
        return dict(seq=i,asset=SCHEDULE[i],leg=leg,input=amount,expected=output,
              minimum=4963*output//5000,impact_pp='-0.123',sent=s,end=e,label='A')
    purchase=quote('buy',2580,2585,DENOM,5000000)
    lot=purchase['minimum']
    same=quote('immediate',2588,2593,lot,620000)
    late=quote('later',3780,3785,lot,625000)
    return purchase,same,late

def panel_test():
    a,b,c=vector()
    z=assess(0,a,b,c)
    assert z['timing_pp']>0 and z['cash_change']<0 and len(z['scenarios'])==10
    assert z['original_quantity']==4963000
    assert assess(0,a,None,c)['cash_change']==z['cash_change']
    assert assess(0,a,None,c)['timing_pp']is None
    assert assess(0,a,b,None)['cash_change']is None
    assert not assess(0)['paired']
    assert assess(0,a,dict(b,sent=2593,end=2598),c)['paired']
    assert assess(0,a,b,dict(c,label='B'))['same_label']is False
    for impact in ('1','-1'):
        assert assess(0,a,b,dict(c,impact_pp=impact))['paired']
    for earlier in [dict(b,sent='2587.9999',end=2591),dict(b,sent=2594,end='2598.00001'),
                    dict(b,input=a['expected']),dict(b,input=True),dict(b,end='2593.0001')]:
        expect_error(assess,0,a,earlier,c)
    for later in [dict(c,sent=3899,end=3900),dict(c,sent=3779),dict(c,leg='immediate'),
                  dict(c,asset='JUP'),dict(c,seq=1),dict(c,minimum=0),dict(c,label=''),
                  dict(c,impact_pp='-1.0000000000001'),dict(c,impact_pp='1.000000001'),
                  dict(c,impact_pp='NaN'),dict(c,expected=True),dict(c,minimum=c['expected'])]:
        expect_error(assess,0,a,b,later)
    expect_error(assess,0,None,None,c)
    expect_error(assess,0,None,b)
    # Equal expected proceeds. Opposite threshold rounding alone makes the apparent gain.
    first=dict(b,expected=630797,minimum=626129)
    last=dict(c,expected=630797,minimum=626130)
    ex=assess(0,a,first,last)
    assert ex['timing_pp']==Q(1,6200) and ex['minimum_timing_low']==-Q(1,6200)
    assert ex['cash_change']==1 and ex['primary_now_change']==0
    sample=[assess(j,*vector(j))for j in range(12)]
    sample[1]=assess(1)
    sample[2]=assess(2,*vector(2)[:2])
    sample[3]=assess(3,vector(3)[0],None,vector(3)[2])
    result=summarize(sample)
    assert result['coverage']==dict(buy=11,immediate=10,later=10,paired=9)
    assert result['cash_micro']['count']==10 and result['paired_cash_micro']['count']==9
    assert result['timing_pp']['positive']==9 and result['cash_micro']['positive']==0
    expect_error(summarize,sample[1:])
    assert SCHEDULE==SCHEDULE[::-1]
    assert set(zip(SCHEDULE[::2],SCHEDULE[1::2]))=={(a,b) for a,b in product(set(SCHEDULE),repeat=2)if a!=b}
    for name in set(SCHEDULE):
        slots=[i for i,v in enumerate(SCHEDULE) if v==name]
        assert len(slots)==4 and sum(i%2 for i in slots)==2
        assert sum((j//2)*180+80*(j%2)for j in slots)==1960
    return result['coverage']

if __name__=='__main__':
    print('Decimal comparisons',decimal_proof())
    print('Accepted amount comparisons',exact_test())
    print('Synthetic coverage',panel_test())
