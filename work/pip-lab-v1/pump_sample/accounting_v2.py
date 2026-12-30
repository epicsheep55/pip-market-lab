"""Validate empirical charges and adjacent pool states. Never simulate a funded order."""
from pathlib import Path
import sys
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
from events import *
def up(x,y):return -(-x//y)
def decomposition(t,d):
    is_buy=t.side=='buy'
    ck(t.side in ('buy','sell'))
    exact_in=is_buy and d.instruction in ('buy_exact_quote_in','buy_exact_quote_in_v2','multi_hop_swap')
    # The archive labels a routed sale 'sell' even where its main table marks a hop.
    ck((d.instruction=='multi_hop_swap')==t.multi_hop if is_buy else d.instruction in ('sell','sell_v2'),'route')
    ck(type(t.multi_hop)is bool)
    ck((is_buy and d.instruction in ('buy','buy_v2'))or exact_in or (not is_buy and d.instruction in ('sell','sell_v2','multi_hop_swap')),'unknown side')
    tag='exact_in'if exact_in else 'exact_out'if is_buy else 'sale'
    y=d.token_amount_exact
    q=d.quote_amount_exact
    net=d.user_quote_amount
    gross=net if exact_in else q
    fees=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
    rates=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
    ck(all(type(x)is int and x>=0 for x in (y,q,net,gross,*fees,*rates)))
    sign=1 if is_buy else -1
    lp=gross+sign*fees[0]
    amount=gross+sign*sum(fees)
    ck(lp==d.quote_with_lp_fee,'LP balance')
    residual=q-amount if exact_in else net-amount
    ck(residual==0 or (exact_in and residual==1),'total fees')
    X,Y=d.r1_exact,d.r2_exact+d.r3_exact
    if is_buy:ck(y<X)
    actual_fee=tuple(up(gross*f,10000)for f in rates)
    if exact_in:
        delta=y-X*gross//(Y+gross)
        by_one=y-X*max(0,gross-1)//(Y+max(0,gross-1))
    elif is_buy:
        delta=gross-up(Y*y,X-y)
        by_one=None
    else:
        delta=gross-Y*y//(X+y)
        by_one=None
    return dict(tag=tag,off=residual,fees_wrong=actual_fee!=fees,delta=delta,one=by_one,
        fee=sum(fees),rate=sum(rates),gross=gross,lp=lp,
        post=(X-sign*y,d.r2_exact+sign*lp,d.r3_exact),side=t.side)
def metrics(records):
    frames=Counter();members=Counter();idles=Counter();fee_totals=defaultdict(Counter)
    matrix=defaultdict(Counter)
    exposures=defaultdict(Counter)
    per_pool={};states={};paired=Counter()
    net=defaultdict(Counter)
    ordered=Counter()
    for events in txs(records):
        first=events[0][0]
        venues={t.venue for t,d in events}
        flags={t.failed for t,d in events}
        amounts={t.fee_lamports for t,d in events}
        tips={t.tip_lamports for t,d in events}
        ck(len(amounts)==1 and all(x>=0 for x in amounts),'repeated fee')
        outcome='mixed'if len(flags)>1 else 'failed'if first.failed else 'landed'
        venue='mixed'if len(venues)>1 else first.venue
        q=net[venue+'_'+outcome]
        q['transactions']+=1;q['legs']+=len(events)
        q['network']+=first.fee_lamports
        q['sum_by_row']+=sum(t.fee_lamports for t,d in events)
        q['multiple']+=len(events)>1
        if outcome=='landed':
            ck(len(tips)==1 and first.tip_lamports>=0,'repeated tip')
            q['tip']+=first.tip_lamports
        if outcome=='failed':ck(tips=={None})
        for t,d in events:
            reason=canon(t,d)
            frames[reason]+=1
            if reason!='kept':continue
            ck(t.pool not in per_pool or per_pool[t.pool]==t.mint,'pool mismatch')
            per_pool[t.pool]=t.mint
            x=decomposition(t,d)
            tag=x['tag']
            y=fee_totals[tag]
            y['rows']+=1
            y['off_by_one']+=x['off']
            y['rounded_fee_mismatch']+=x['fees_wrong']
            y['curve_exact']+=x['delta']==0
            y['curve_1_less']+=x['one']==0
            y['curve_other']+=x['delta']!=0 and x['one']!=0
            y['zero']+=int(x['gross']==0 or d.token_amount_exact==0)
            y['fees']+=x['fee'];y['gross']+=x['gross']
            y['multi_hop']+=t.multi_hop
            matrix[tag][str(x['rate'])]+=1
            members[d.instruction+'_'+t.side]+=1
            exposures[tag]['token_2022']+=int(t.token_2022 is True)
            exposures[tag]['mayhem']+=int(t.mayhem is True)
            exposures[tag]['virtual_nonzero']+=int(d.r3_exact!=0)
            if t.pool in states:
                prev,pk,symbol,mode=states[t.pool]
                curr=(d.r1_exact,d.r2_exact,d.r3_exact)
                paired['comparisons']+=1
                paired['match']+=prev==curr
                paired['gap']+=prev!=curr
                paired['token_changed']+=prev[0]!=curr[0]
                paired['quote_changed']+=prev[1]!=curr[1]
                paired['virtual_changed']+=prev[2]!=curr[2]
                if prev!=curr:paired['gap_after_'+mode]+=1
                ck(symbol==t.mint and pk<key(t))
            states[t.pool]=(x['post'],key(t),t.mint,tag)
            ordered[t.pool]+=1
    ck(sum(v['rows']for v in fee_totals.values())==frames['kept']==sum(members.values()))
    ck(paired['comparisons']+len(states)==frames['kept'])
    return dict(filters=frames,instructions=members,distinct=dict(pools=len(per_pool),coins=len(set(per_pool.values())),
             pools_single=sum(v==1 for v in ordered.values()),busiest_rows=max(ordered.values())),
             by_instruction=fee_totals,rates_bps=matrix,features=exposures,network=net,steps=paired)
def results():
    c=Counter();body=metrics(feed(c))
    ck(c['attempts']==sum(body['filters'].values())==sum(q['legs']for q in body['network'].values()))
    return dict(plan=PLAN,inputs=DATA,code={v:sha((HERE/v).read_bytes())for v in ('accounting_v2.py','events.py','Change-2.md','Check1.json')},coverage=c,counts=body)
if __name__=='__main__':
    result=results()
    b=encode(result)
    f=HERE/'Measured.json'
    if sys.argv[1:]==['record']:print(save(f,b))
    else:ck(f.read_bytes()==b)
    print(result['counts']['distinct'],result['counts']['steps'])
    print(result['counts']['by_instruction'])
