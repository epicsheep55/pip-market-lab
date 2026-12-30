"""PIP-114 independent accounting and chronological aggregation. No I/O."""
from bisect import bisect_right
from collections import Counter, namedtuple

Leg = namedtuple('Leg','pool ts order side instruction modern mayhem pre post rates gross fee tag')
CUTS = (1000,100000,4000000)
BANDS = ('below_1000','1000_to_99999','100000_to_3999999','4000000_or_more')
REASONS = ('no_predecessor','same_transaction','event_exception','reserve_change','rate_change','usable')
TAGS = ('formula','remainder','multi','zero','none')

def need(ok, why='inconsistent arithmetic'):
    if not ok:raise ValueError(why)

def broad(t,d,wrapped):
    if t.failed:return 'failed'
    if t.venue!='pumpswap':return 'curve'
    if t.migration_pool is not True:return 'other_pool'
    if not t.pool or not t.mint or t.pool_base_mint!=t.mint or t.pool_quote_mint!=wrapped:
        return 'unbound'
    if d.r1_exact<=0 or d.r2_exact<=0 or d.r2_exact+d.r3_exact<=0:return 'empty'
    return 'kept'

def leg(t,d):
    direction={'buy':1,'sell':-1}[t.side]
    kind=d.instruction
    spend=kind in {'buy_exact_quote_in','buy_exact_quote_in_v2','multi_hop_swap'}
    need(type(t.multi_hop)is bool)
    if direction==1:
        need((spend or kind in ('buy','buy_v2')) and t.multi_hop==(kind=='multi_hop_swap'))
    else:
        need(kind in ('sell','sell_v2'))
    rates=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
    charges=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
    units=d.token_amount_exact
    quantity=d.quote_amount_exact
    user=d.user_quote_amount
    need(all(type(n)is int and n>=0 for n in (*rates,*charges,units,quantity,user)))
    # On exact-input purchases the quoted amount is inclusive. The user
    # field is the exclusive gross. In all other cases the quote is exclusive.
    gross,reported=(user,quantity) if spend else (quantity,user)
    fee=sum(charges)
    residual=reported-(gross+direction*fee)
    need(residual==0 or (spend and residual==1),'total')
    transfer=gross+direction*charges[0]
    need(d.quote_with_lp_fee==transfer,'LP arithmetic')
    base=d.r1_exact
    effective=d.r2_exact+d.r3_exact
    need(direction<0 or units<base)
    # Compute each ceiling using the preliminary basis, then cap the available
    # amount. Every rejected leg remains a possible predecessor or follow-up.
    basis=(quantity*10000)//(10000+sum(rates)) if spend else gross
    expect=tuple((basis*rate+9999)//10000 for rate in rates)
    formula_gross=min(basis,quantity-sum(expect)) if spend else gross
    if charges!=expect or formula_gross!=gross:tag='formula'
    elif residual:tag='remainder'
    elif t.multi_hop:tag='multi'
    elif not units or not gross:tag='zero'
    else:tag='none'
    pre=(base,effective)
    post=(base-direction*units,effective+direction*transfer)
    need(type(t.token_2022)is bool and (type(t.mayhem)is bool or t.mayhem is None),'flags')
    return Leg(t.pool,t.ts,(t.slot,t.idx,t.seq),t.side,kind,t.token_2022,t.mayhem,
               pre,post,rates,gross,fee,tag)

def prior(prev,cur):
    if prev is None:return 'no_predecessor'
    need(prev.pool==cur.pool)
    if prev.order[:2]==cur.order[:2]:return 'same_transaction'
    if prev.tag!='none' or cur.tag!='none':return 'event_exception'
    if prev.post!=cur.pre:return 'reserve_change'
    if prev.rates!=cur.rates:return 'rate_change'
    return 'usable'

def counts(keys,items):
    c=Counter(items)
    need(set(c)<=set(keys))
    return {name:c[name]for name in keys}

def describe(zeros):
    amounts=sorted(z.gross for z in zeros)
    n=len(amounts)
    return dict(rows=n,side=counts(('buy','sell'),(x.side for x in zeros)),
        instructions=dict(Counter(x.instruction for x in zeros)),
        token_2022=sum(x.modern for x in zeros),mayhem=sum(x.mayhem is True for x in zeros),
        mayhem_unknown=sum(x.mayhem is None for x in zeros),
        gross_positive=sum(q>0 for q in amounts),
        gross_lamports_sum=sum(amounts),
        gross_bins=counts(BANDS,(BANDS[bisect_right(CUTS,q)]for q in amounts)),
        minimum=amounts[0]if n else None,maximum=amounts[-1]if n else None,
        lower_median=amounts[(n-1)//2]if n else None,
        reported_fee_positive=sum(x.fee>0 for x in zeros),reported_fee_lamports=sum(x.fee for x in zeros),
        pools=len({x.pool for x in zeros}),transactions=len({x.order[:2]for x in zeros}),
        slots=len({x.order[0]for x in zeros}))

def combine(stream,end):
    last={}
    first={}
    follows={}
    exceptions=Counter()
    paid_pools=set()
    ordered_both=set()
    zeros=[]
    observations=[]
    frontier=None
    for x in stream:
        if frontier:
            need(frontier.order<x.order and frontier.ts<=x.ts,'out of order')
            need(frontier.order[:2]!=x.order[:2] or frontier.ts==x.ts,'transaction time')
        need(x.ts<end,'outside')
        frontier=x
        p=x.pool
        previous=last.get(p)
        last[p]=x
        # Bind the first broad event before testing either its eligibility or side.
        if p in first and p not in follows:
            anchor=first[p][0]
            if anchor.ts+960<=end and 900<=x.ts-anchor.ts<960:
                follows[p]=(x,prior(previous,x))
        exceptions[x.tag]+=1
        if x.tag!='none':continue
        if sum(x.rates):
            paid_pools.add(p)
            continue
        verdict=prior(previous,x)
        zeros.append(x)
        observations.append(verdict)
        if x.side=='buy':
            first.setdefault(p,(x,verdict))
        elif p in first:
            anchor=first[p][0]
            if x.ts>anchor.ts and x.order[:2]>anchor.order[:2]:
                ordered_both.add(p)
    groups={'all':describe(zeros)}
    prevs={'all':counts(REASONS,observations)}
    sides={}
    for side in ('buy','sell'):
        take=[x for x in zeros if x.side==side]
        sides[side]={x.pool for x in take}
        groups[side]=describe(take)
        prevs[side]=counts(REASONS,(q for x,q in zip(zeros,observations,strict=True) if x.side==side))
    buy,sell=sides['buy'],sides['sell']
    both=buy&sell
    need(set(first)==buy and ordered_both<=both)
    pools=dict(broad=len(last),any_zero=len(buy|sell),buy=len(buy),sell=len(sell),
               both=len(both),later_transaction_and_timestamp=len(ordered_both),
               also_nonzero=len((buy|sell)&paid_pools),zero_only=len((buy|sell)-paid_pools),
               any_eligible_nonzero=len(paid_pools))
    start_reasons=counts(REASONS,(v for _,v in first.values()))
    alignment=Counter()
    for p,(anchor,reason) in first.items():
        window='outside' if anchor.ts+960>end else ('observed' if p in follows else 'missing')
        alignment[reason+'/'+window]+=1
    window_counts=counts(('outside','missing','observed'),(k.split('/')[1] for k in alignment.elements()))
    need(window_counts['observed']==len(follows))
    transitions=Counter()
    usable_pairs=usable_sales=0
    for p,(x,reason)in follows.items():
        initial=first[p][1]
        rate='zero' if sum(x.rates)==0 else 'nonzero'
        transitions['/'.join((initial,x.tag,reason,rate,x.side))]+=1
        if initial==reason=='usable' and rate=='zero':
            usable_pairs+=1
            usable_sales+=int(x.side=='sell')
    selected=dict(eligibility=counts(TAGS,(x.tag for x,_ in follows.values())),
                  predecessor=counts(REASONS,(q for _,q in follows.values())),
                  sides=counts(('buy','sell'),(x.side for x,_ in follows.values())),
                  zero_rate=sum(not sum(x.rates)for x,_ in follows.values()),
                  eligible_zero=sum(not sum(x.rates)and x.tag=='none' for x,_ in follows.values()),
                  eligible_zero_sell=sum(not sum(x.rates)and x.tag=='none' and x.side=='sell' for x,_ in follows.values()),
                  issues=dict(transitions))
    return dict(broad=sum(exceptions.values()),checks=counts(TAGS,exceptions.elements()),zeros=groups,
                pools=pools,predecessors=prevs,first_buy=dict(total=len(first),predecessor=start_reasons,
                    windows=window_counts,alignment=dict(alignment),selected=selected,
                    two_usable_zero=usable_pairs,two_usable_zero_ending_sale=usable_sales))
