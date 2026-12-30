"""Artificial histories only. Names are abstract array positions. No identifier is saved."""
from types import SimpleNamespace as S
from itertools import product

def challenge(m):
    checked={}
    def test(group,p):
        if not p:raise ValueError('synthetic check failed in '+group)
        checked[group]=checked.get(group,0)+1
    def event(t,seq=0,side='buy',rate=0,tag='none',**kw):
        x=m.Leg(0,t,(t+100,0,seq),side,side,True,False,(50,70),(50,70),(rate,0,0,0),1,0,tag)
        return x._replace(**kw)
    def run(stream,end=960):
        return m.combine(iter(stream),end)
    base=event(-1,side='sell')
    buy=event(0)
    for t,tag,rate,side in product((899,900,959,960),('none','multi'),(0,1),('buy','sell')):
        x=event(t,side=side,tag=tag,rate=rate)
        f=run([base,buy,x],999)['first_buy']
        hit=900<=t<960
        ok=hit and tag=='none' and not rate
        test('window_grid',f['windows']['observed']==int(hit) and f['windows']['missing']==int(not hit)
            and f['two_usable_zero']==int(ok) and f['two_usable_zero_ending_sale']==int(ok and side=='sell'))
    for end,label in [(959,'outside'),(960,'observed'),(961,'observed')]:
        f=run([base,buy,event(900,side='sell')],end)['first_buy']
        test('archive_limit',f['windows'][label]==1 and f['two_usable_zero']==int(end>=960))
    f=run([buy,event(5),event(905,side='sell')],1000)['first_buy']
    test('first_only',f['total']==1 and f['predecessor']['no_predecessor']==1
        and f['two_usable_zero']==0 and f['selected']['sides']['sell']==1)
    f=run([base,buy,event(10),event(965,side='sell')],1000)['first_buy']
    test('first_only',f['windows']['missing']==1)
    for a in [event(900,tag='multi'),event(900,rate=9),event(900,pre=(1,2)),event(900)]:
        f=run([base,buy,a,event(901,side='sell'),event(902,side='sell')])['first_buy']
        test('no_substitution',f['selected']['sides']['buy']==1 and f['two_usable_zero_ending_sale']==0
            and f['selected']['eligibility'][a.tag]==1 and f['selected']['zero_rate']==int(not sum(a.rates)))
    f=run([base,buy,event(899,tag='multi'),event(900),event(901,side='sell')])['first_buy']
    test('immediate',f['selected']['predecessor']['event_exception']==1 and not f['two_usable_zero'])
    f=run([base,buy,event(899,rate=9),event(900),event(901,side='sell')])['first_buy']
    test('immediate',f['selected']['predecessor']['rate_change']==1)
    f=run([base,buy,event(900,pool=1,side='sell')])['first_buy']
    test('pool_scope',f['windows']['missing']==1)
    for seller,ordered in [(event(0,1,side='sell'),0),(event(0,side='sell',order=(100,1,0)),0),
                           (event(1,side='sell'),1),(event(1,side='sell',tag='formula'),0)]:
        g=run([buy,seller])
        test('clock_order',g['pools']['later_transaction_and_timestamp']==ordered)
    g=run([event(-1,rate=1),buy,event(1,side='sell',rate=0)])
    test('overlap',g['pools']['both']==g['pools']['also_nonzero']==1)
    for stream in ([buy,buy],[buy,event(-1)],[buy,event(1,order=(100,0,1))]):
        try:run(stream)
        except ValueError:test('order_rejection',True)
        else:test('order_rejection',False)
    bad=event(1,tag='multi',rate=20,pre=(1,1))
    for prev,x,label in [(None,bad,'no_predecessor'),(buy,bad._replace(order=(100,0,1)),'same_transaction'),
                         (buy,bad,'event_exception'),(bad,buy,'event_exception'),
                         (buy,bad._replace(tag='none'),'reserve_change'),(buy,event(1,rate=1),'rate_change'),
                         (buy,event(1),'usable')]:
        test('precedence',m.prior(prev,x)==label)
    amounts=[1,999,1000,99999,100000,3999999,4000000,4000001]
    sizes=m.describe([buy._replace(gross=q)for q in reversed(amounts)])
    test('bands',list(sizes['gross_bins'].values())==[2]*4 and sizes['lower_median']==99999)
    test('bands',all(m.describe([])[k]is None for k in ('minimum','maximum','lower_median')))
    test('bands',m.describe([buy])['lower_median']==1)
    # Direction, preliminary rounding, one-lamport remainder, charge mismatch, route and zero.
    def real(side,inst,total,user,charge,*,multi=False,units=4):
        t=S(side=side,pool=0,ts=1,slot=0,idx=0,seq=0,multi_hop=multi,token_2022=False,mayhem=False)
        exact=inst in ('buy_exact_quote_in','buy_exact_quote_in_v2','multi_hop_swap')
        d=S(instruction=inst,quote_amount_exact=total,user_quote_amount=user,token_amount_exact=units,
            lp_fee_bps=100,protocol_fee_bps=0,creator_fee_bps=0,cashback_bps=0,lp_fee=charge,
            protocol_fee=0,creator_fee=0,cashback=0,r1_exact=500,r2_exact=50,r3_exact=30,
            quote_with_lp_fee=(user if exact else total)+(charge if side=='buy' else -charge))
        return m.leg(t,d)
    x=real('buy','buy_exact_quote_in',101,100,1)
    test('accounting',x.tag=='none' and x.post==(496,181) and x.gross==100 and x.fee==1)
    test('accounting',real('buy','buy_exact_quote_in_v2',102,100,1).tag=='remainder')
    test('accounting',real('buy','buy',100,101,1).tag=='none')
    test('accounting',real('buy','buy',100,100,0).tag=='formula')
    test('accounting',real('buy','multi_hop_swap',101,100,1,multi=True).tag=='multi')
    test('accounting',real('sell','sell',20,19,1).post==(504,61))
    test('accounting',real('sell','sell',20,20,0,multi=True).tag=='formula')
    test('accounting',real('sell','sell_v2',0,0,0,multi=True).tag=='multi')
    test('accounting',real('sell','sell_v2',0,0,0).tag=='zero')
    return dict(checks=sum(checked.values()),groups=checked)
