"""Synthetic one-tick accounting checks. No inputs, files, network or live data."""
from decimal import Decimal as D, ROUND_HALF_UP
from itertools import product
from collections import defaultdict
from fractions import Fraction as F
import json

def summary(tape):
    p = [x[0] for x in tape]
    return (p[0], max(p), min(p), p[-1], sum(q for _,q in tape),
            sum(a*q for a,q in tape), len(tape), tape[-1][1])

def change(tape, d):
    p,q = tape[-1]
    return tape[:-1]+((p+d,q),)

def support_bound(s):
    # Necessary only. Unit ticks and minimum trade size 1 in this demonstration.
    o,h,l,c,v,Q,n,q = s
    if not (n>=1 and 0<l<=o<=h and l<=c<=h and 1<=q<=v):
        return False
    if n==1:
        return l==h and v==q and Q==c*q
    prior_v,prior_Q = v-q,Q-c*q
    required = [o]+sorted({l,h}-{o,c})
    if prior_v<n-1 or n-1<len(required):
        return False
    extra=prior_v-len(required)
    return sum(required)+l*extra<=prior_Q<=sum(required)+h*extra

def size_bounds(s):
    # Bounds for the unknown last size. Exact aggregates, unit minimum.
    o,h,l,c,v,Q,n,_=s
    if n==1:
        return v,v
    terms=[F(v-(n-1))]
    if c>l:
        terms.append(F(Q-l*v,c-l))
    if c<h:
        terms.append(F(h*v-Q,h-c))
    return 1,min(terms)

def enumerate_changes():
    # Check every tape on this closed synthetic grid, including boundary rejections.
    grid=tuple(product(range(1,6),range(1,3)))
    tapes=checks=out=0
    possible=defaultdict(set)
    for n in range(1,5):
        for tape in product(grid,repeat=n):
            tapes+=1
            s=summary(tape)
            assert support_bound(s)
            o,h,l,c,v,Q,n,q=s
            lower,upper=size_bounds(s)
            assert lower<=q<=upper
            prices=[p for p,_ in tape]
            for d in (-1,1):
                if not 1<=c+d<=5:
                    out+=1
                    continue
                nxt=summary(change(tape,d))
                O,H,L,C,V,T,N,z=nxt
                assert (V,N,z)==(v,n,q) and C==c+d and T==Q+d*q
                assert T-C*q==Q-c*q and F(T,V)-F(Q,v)==F(d*q,v)
                assert O==(C if n==1 else o)
                assert H==(h-1 if d<0 and c==h and prices.count(h)==1 else max(h,C))
                assert L==(l+1 if d>0 and c==l and prices.count(l)==1 else min(l,C))
                assert support_bound(nxt)
                lower,upper=size_bounds(nxt)
                assert lower<=q<=upper
                possible[s,d].add((H,L))
                checks+=1
    assert checks+out==2*tapes
    highs=sum(len({h for h,l in vals})>1 for vals in possible.values())
    lows=sum(len({l for h,l in vals})>1 for vals in possible.values())
    assert highs+lows==sum(len(vals)>1 for vals in possible.values())
    return dict(tapes=tapes,valid_substitutions=checks,price_bound_rejections=out,
                distinct_summary_direction_keys=len(possible),
                ambiguous_extreme_keys=highs+lows,ambiguous_highs=highs,ambiguous_lows=lows)

def counterexamples():
    # Identical summaries can require incompatible updated extremes.
    a,b=[tuple((p,1) for p in ps) for ps in [(2,1,3,3,4),(2,1,2,4,4)]]
    assert summary(a)==summary(b)
    assert [summary(change(t,-1))[1] for t in (a,b)]==[3,4]
    assert [summary(change(t,-1))[5] for t in (a,b)]==[12,12]
    # Last size cannot be replaced by total volume or mean trade size.
    x,y=[tuple(zip((10,9,11,10),qs)) for qs in [(2,1,1,1),(1,1,1,2)]]
    assert summary(x)[:-1]==summary(y)[:-1]
    assert [summary(change(t,1))[5] for t in (x,y)]==[51,52]
    # An apparently valid VWAP can imply an impossible residual.
    assert not support_bound((100,110,100,110,10,1050,2,9))
    assert not support_bound((100,100,100,100,10,1000,11,1))
    # Exact unit-grid feasibility with four distinct pinned prices.
    # Each price appears once. Five units force exactly one doubled trade.
    feasible=sorted({12+p for p in [2,5,1,4]})
    assert 15 not in feasible
    # Directional fields can stay ambiguous even if total turnover is known.
    old=((100,1),(100,1))
    new=change(old,1)
    assert [old[i][0] for i in (0,1)]==[100,100]
    assert [new[i][0] for i in (0,1)]==[100,101]
    # Rounded amounts are joint constraints. All values positive, nearest cent, half up.
    def interval(turnover,avg):
        h=D('.005')
        return max(D(turnover)-h,2*(D(avg)-h)),min(D(turnover)+h,2*(D(avg)+h))
    lo,hi=interval('1.01','.50')
    L,H=interval('1.02','.51')
    delta=D('.005')
    assert lo<hi and L<H and hi+delta==L
    # Right endpoint excluded. There is no common value even though the bounds touch.
    assert max(lo,L-delta)>=min(hi,H-delta)
    # A nonzero grid origin changes the modulo check.
    assert D('.23')%D('.10')!=0 and (D('.23')-D('.03'))%D('.10')==0
    # Same-score rank with a binding threshold and an exact tie at the up tick.
    def eligible(d):
        values={'A':(D('24.999')+D('.001')*d)*4,'B':D('100')}
        return sorted([s for s,v in values.items() if v>=D('99.995')],key=lambda s:(-values[s],s))
    ranks=[eligible(d) for d in (-1,0,1)]
    assert ranks==[['B'],['B','A'],['A','B']]
    assert D('99.996').quantize(D('.01'),rounding=ROUND_HALF_UP)==D('100')
    # A single replacement can affect multiple windows in distinct roles.
    tape=((98,1),(100,2),(103,1))
    alt=((98,1),(101,2),(103,1))
    assert [summary(t)[5] for t in (tape[:2],alt[:2],tape[1:],alt[1:])]==[298,300,303,305]
    assert summary(alt)[5]-summary(tape)[5]==2
    return dict(old_OHLCVQ_n_q=summary(a),new_highs=[3,4],new_total=12,
                possible_turnovers_if_last_size_unknown=[51,52],
                unit_grid_total_values_for_four_distinct_prices=feasible,
                rank_lists_down_unchanged_up=ranks,
                turnover_intervals_left_closed_right_open=[[str(lo),str(hi)],[str(L),str(H)]])

def linked_starts(n=36):
    # Initial price fixed at 100. Each subsequent print is either 99 or 101.
    # Each revised close is the next denominator. No trading strategy is modeled.
    best={100:0}
    for _ in range(n):
        best={p:max(count+int(p>prev) for prev,count in best.items()) for p in (99,101)}
    # Telescoping product of price ratios equals final price / initial price.
    assert max(best.values())==(n+1)//2 and max(best)==101
    return dict(windows=n,individual_positive_possible=n,max_joint_positive=max(best.values()),
                joint_final_ratios=[str(F(x,100)) for x in sorted(best)],
                incompatible_product_if_individually_maximized=round(float(F(101,100)*F(101,99)**(n-1)),7))

print(json.dumps(dict(grid=enumerate_changes(),examples=counterexamples(),linked=linked_starts()),indent=2))
