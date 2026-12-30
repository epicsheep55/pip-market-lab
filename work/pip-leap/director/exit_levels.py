"""Explanatory stress diagnostic. This reads the closed first sample only, never period B.
All threshold numbers are exact fractions of the original opening mark until display.
"""
from fractions import Fraction as F
from math import ceil,floor
from collections import Counter
from exit_independent import A,verified,BASE,FEE,RENT,run

def bounds(principal,locked,stress=False):
    p=F(principal)
    b=p+locked*RENT+FEE
    after=p*BASE*(F(99,100) if stress else 1)
    return {
      # Legacy tests net <= 85% of basis. Floor means the first NON-stop is a weak inequality.
      'first_safe':(floor(b*F(85,100)+FEE)+1)/after,
      'mark_cut':F(85,100)*b/p,
      'mark_tp1':F(6,5)*b/p,
      'mark_tp2':F(7,5)*b/p,
      'cash_positive':(floor(b+FEE)+1)/after,
      'sale_tp1':max(F(6,5)*b/p,2*ceil(F(3,5)*b+FEE)/after),
      'sale_tp2':max(F(7,5)*b/p,4*ceil(F(7,20)*b+FEE)/after),
      'unchanged_margin':floor(after)-FEE-F(85,100)*b,
    }

def verify():
    epsilon=F(1,10**16)
    checked=0
    for p in (420000,500000,620000,723662,795000,820000):
        for lock in (0,754475,767350,1521825):
            for stress in (False,True):
                limits=bounds(p,lock,stress)
                b=p+FEE+lock*RENT
                def gross(r,t=4):
                    return floor(r*p*t*BASE*(F(99,100) if stress else 1)/4)
                tests={
                   'first_safe':lambda x:gross(x)-FEE>b*F(17,20),
                   'mark_cut':lambda x:x*p<=b*F(17,20),
                   'cash_positive':lambda x:gross(x)-FEE>b,
                   'mark_tp1':lambda x:x*p>=b*F(6,5),
                   'mark_tp2':lambda x:x*p>=b*F(7,5),
                   'sale_tp1':lambda x:gross(x,2)-FEE>=b*F(3,5) and x*p>=b*F(6,5),
                   'sale_tp2':lambda x:gross(x,1)-FEE>=b*F(7,20) and x*p>=b*F(7,5)}
                for key,evaluate in tests.items():
                    r=limits[key]
                    assert evaluate(r)
                    assert not evaluate(r+(epsilon if key=='mark_cut' else -epsilon))
                    checked+=2
    return checked

def universal(locked,stress=False):
    # Ignore wallet availability and future route prices. This is an upper bound on allowed principal.
    fixed=locked*RENT+FEE
    cap=floor(820000-fixed)
    factor=BASE*(F(99,100) if stress else 1)
    slope=factor-F(85,100)
    constant=F(85,100)*fixed+FEE
    # Continuous upper and lower envelopes differ by <1 micro, bracketing all rounding ambiguity.
    forced=min(cap,floor(constant/slope))
    always_safe=min(cap+1,ceil((constant+1)/slope))
    ambiguity=[(p,bounds(p,locked,stress)['first_safe']>1) for p in range(forced+1,always_safe)]
    # Drop proceeds rounding, use the most favorable allowed principal, and retain both actual charges.
    lower_first=(F(6,5)+(F(6,5)*fixed+2*FEE)/cap)/factor
    lower_second=(F(7,5)+(F(7,5)*fixed+4*FEE)/cap)/factor
    assert not forced or bounds(forced,locked,stress)['first_safe']>1
    assert always_safe>cap or bounds(always_safe,locked,stress)['first_safe']<=1
    return {'cap':cap,'forced_through':forced,'safe_from':always_safe if always_safe<=cap else None,
            'ambiguous':ambiguity,'first_at_least':float(lower_first),'second_at_least':float(lower_second)}

def aggregate():
    data=run()
    source=verified(A/'prices-a.json','3c9d6cd34c69a00725dbcb07a21d0f5c06bcd86728211b3e890df65548fd4e60')
    market={key[1:]:{b[0]:b for b in verified(A/'a'/(key[1:]+'.json'),v['sha256'])['data']['bars']} for key,v in source['sources'].items()}
    groups={}
    for key,lots in data.items():
        counts=Counter()
        for row in lots:
            if 'excluded' in row:
                counts['incomplete']+=1
                continue
            counts['complete']+=1
            panels=[market[row['asset']][row['start']+i*300] for i in range(12)]
            opening=panels[0][1]
            limits=bounds(row['amount_in'],row['bond'])
            best=max(p[2]/opening for p in panels)
            close=[b[4]/opening for b in panels[:-1]]
            reopen=[b[1]/opening for b in panels[1:]]
            counts['high20']+=int(best>=F(6,5))
            counts['ceiling_positive']+=int(best>=limits['cash_positive'])
            counts['high_mark']+=int(best>=limits['mark_tp1'])
            counts['close_mark']+=int(max(close)>=limits['mark_tp1'])
            counts['high_net']+=int(best>=limits['sale_tp1'])
            counts['consecutive']+=int(any(c>=limits['mark_tp1'] and o>=limits['sale_tp1'] for c,o in zip(close,reopen)))
            counts['paid_first']+=row['base']['staged']['first']
            counts['unchanged_stop']+=int(limits['first_safe']>1)
            counts['open_stop_on_haircut']+=int(bounds(row['amount_in'],row['bond'],True)['first_safe']>1)
            assert (best>=limits['cash_positive'])==(row['base']['staged']['ideal']>0)
        if counts['complete']:
            assert counts['paid_first']<=counts['consecutive']<=counts['high_net']<=counts['high_mark']<=counts['high20']
            groups[key]=dict(counts)
    return groups

if __name__=='__main__':
    print('Synthetic strict boundaries',verify())
    for lock in (0,767350,1521825):
        print(lock,{k:round(float(v),10) for k,v in bounds(723662,lock).items()})
        print(universal(lock),universal(lock,True))
    print(aggregate())
