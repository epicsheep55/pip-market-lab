"""C50-SOL-1. One precommitted comparison on saved historical prices."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare import HERE, LAB, H, L, R, U, D, epoch, stamp, hashed, encoded, table, keep, prepare
from collections import Counter
from decimal import ROUND_CEILING, ROUND_FLOOR
import json

PREFLIGHT = '249c67992f1ae4618c31aed037e9cecf053a4aa96361e1a22696ac7c2fb249dd'
ZERO,START,TEN,MAX,MIN,STOP = map(D, ('0','8','10','.50','.42','.85'))
TIERS = dict(base=(D('.001'), ZERO),stress=(D('.002'), D('.0002')))
RULE = {k:D(v) for k,v in json.loads((LAB/'teams/quantity_hold/Rules.json').read_bytes())['SOL'].items()}

def tick(reference,rate,buy):
    unit = RULE['tick']
    raw = reference*(1+rate if buy else 1-rate)
    return (raw/unit).to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR)*unit

def within(price,q):
    return (price>0 and RULE['minimum']<=q<=RULE['maximum'] and q%RULE['step']==0
            and max(RULE['quote_min'],RULE['min_funds'])<=price*q<=RULE['quote_max'])

def lot(ref,cap,rate,fixed):
    price = tick(ref,rate,True)
    step = RULE['step']
    q = ((cap-fixed)//(price*step*(1+rate)))*step
    principal = q*price
    debit = principal*(1+rate)+fixed
    assert debit<=cap<(q+step)*price*(1+rate)+fixed
    why = ('bounds' if not within(price,q) else 'floor' if principal<MIN else
           'stop_bounds' if not within(tick(price*STOP,rate,False),q) else '')
    return dict(raw=ref,price=price,units=q,principal=principal,debit=debit,why=why)

def close_lot(bars,d,opening,rate,fixed,passive):
    e = d+H
    scheduled = U-H if passive else e+72*H
    assert e<scheduled<U
    q,buy,debit = opening['units'],opening['price'],opening['debit']
    threshold = buy*STOP
    previous_low = None
    for t in range(e,scheduled+H,H):
        op,hi,lo,cl = bars[t]
        if t==scheduled:
            reason,raw='time',op
        elif not passive and lo<=threshold:
            reason,raw='stop',min(op,threshold)
        else:
            assert within(tick(cl,rate,False),q), ('unpriced mark',stamp(t))
            previous_low = lo if previous_low is None else min(previous_low,lo)
            continue
        sell = tick(raw,rate,False)
        assert within(sell,q),('unpriced sale',stamp(d),stamp(t),debit)
        credit = q*sell*(1-rate)-fixed
        net = credit-debit
        gross = q*(raw-opening['raw'])
        prices = q*(buy-opening['raw']+raw-sell)
        commissions = q*(buy+sell)*rate
        assert gross-net==prices+commissions+2*fixed>=0
        return dict(entry=stamp(e),scheduled=stamp(scheduled),exit=stamp(t),reason=reason,
            prior_min_low=previous_low,threshold='' if passive else threshold,
            exit_open=op,stop_bar_low=lo if reason=='stop' else '',raw_buy=opening['raw'],raw_sell=raw,
            units=q,buy=buy,sell=sell,principal=q*buy,debit=debit,credit=credit,
            net=net,gross=gross,price_cost=prices,commission=commissions,fixed_total=2*fixed,
            total_cost=gross-net,elapsed_to_exit_bar_h=(t-e)//H)
    raise AssertionError('withhold unresolved exit')

def account(bars,calendar,tier,rule,cache,ledger,reviews,monthly):
    passive = rule=='passive'
    rate,fixed = TIERS[tier]
    cash,peak,draw = START,START,ZERO
    header = dict(tier=tier,rule=rule)
    trades = []
    states = Counter()
    last = L-1
    for row in calendar:
        if row['status']!='eligible': continue
        d = epoch(row['decision'])
        if passive and d!=epoch('2025-08-11'): continue
        assert last<d
        cap = min(MAX,cash/TEN)
        status = 'skip_signal'
        a = dict(**header,decision=row['decision'],cash_before=cash,cap=cap,rate=rate,fixed=fixed)
        checks = dict.fromkeys([p+k for p in ['close_','open_'] for k in
                               ['raw','price','units','principal','debit','why']],'')
        if rule!='candidate' or row['select']:
            key = tier,d,cap,passive
            if key not in cache:
                prior = lot(bars[d-H][3],cap,rate,fixed)
                opened = None if prior['why'] else lot(bars[d+H][0],cap,rate,fixed)
                sale = None if not opened or opened['why'] else close_lot(bars,d,opened,rate,fixed,passive)
                cache[key] = prior,opened,sale
            prior,opened,sale = cache[key]
            for prefix,part in [('close_',prior),('open_',opened)]:
                if part: checks.update({prefix+k:v for k,v in part.items()})
            if sale is None:
                status = 'reject_close' if prior['why'] else 'reject_open'
            else:
                status = 'settled'
                assert MIN<=sale['principal']<sale['debit']<=cap
                free = cash-sale['debit']
                cash = free+sale['credit']
                assert free>=0 and cash==a['cash_before']+sale['net']
                peak = max(peak,cash)
                draw = max(draw,peak-cash)
                last = epoch(sale['exit'])
                trades.append(dict(**a,**sale,free_after_buy=free,settled=cash))
        states[status]+=1
        reviews.append(dict(**a,**checks,status=status,settled=cash))
    ledger.extend(trades)
    assert states.total()==(1 if passive else 68)
    assert cash==START+sum(t['net'] for t in trades)
    for month in sorted({stamp(t)[:7] for t in range(L,U,24*H)}):
        rows = [t for t in trades if t['exit'][:7]==month]
        monthly.append(dict(**header,month=month,sales=len(rows),net=sum((t['net'] for t in rows),ZERO),
                         proceeds=sum((t['credit'] for t in rows),ZERO)))
    best = max([ZERO]+[t['net'] for t in trades])
    late = [t for t in trades if epoch(t['entry'])>=R]
    totals = {k:sum((t[k] for t in trades),ZERO) for k in ['debit','credit','gross','total_cost','net']}
    assert totals['gross']-totals['total_cost']==totals['net']==totals['credit']-totals['debit']
    return dict(**header,scheduled=states.total(),skipped=states['skip_signal'],rejected_close=states['reject_close'],
         rejected_open=states['reject_open'],sales=len(trades),stops=sum(t['reason']=='stop' for t in trades),
         wins=sum(t['net']>0 for t in trades),missing_prices=0,open_lots=0,**totals,cash=cash,
         largest_net_winner=best,without_best=cash-best,settled_drawdown=draw,
         later_entries=len(late),later_net=sum((t['net'] for t in late),ZERO),
         elapsed_to_exit_bars_h=sum(t['elapsed_to_exit_bar_h'] for t in trades))

def main(mode):
    bars,calendar,pin,comparisons = prepare()
    assert pin==PREFLIGHT
    inputs = dict(preflight=pin,script=hashed(HERE/'replay.py'),prices='KuCoin SOL and BTC hourly',
                  rules=RULE,costs=TIERS,cap=MAX,minimum=MIN,stop=STOP)
    release = keep('Release.json',encoded(inputs),mode=='seal')
    if mode=='seal':
        print('Unpriced release',release)
        return
    assert sys.argv[2:]==[release]
    cache,ledger,reviews,monthly,accounts,tests = {},[],[],[],[],{}
    for tier in TIERS:
        monday,cand,hold = [account(bars['SOL'],calendar,tier,name,cache,ledger,reviews,monthly)
                            for name in ['monday','candidate','passive']]
        accounts.extend([cand,monday,hold])
        bound = max(START,monday['cash'],hold['cash'])
        tests[tier] = dict(beat_cash=cand['cash']>START,beat_monday=cand['cash']>monday['cash'],
            beat_passive=cand['cash']>hold['cash'] if hold['sales'] else None,
            beat_available_without_best=cand['without_best']>bound,invested_passive=bool(hold['sales']),
            complete_success=bool(hold['sales']) and cand['without_best']>bound,
            hundred_sales=cand['sales']>=100)
    results = {'release':release,'conditions':tests,'distinct_pricing_attempts':len(cache),
               'historical_only':True,'qualifying_sales':0,'files':{}}
    for name,rows in [('Accounts',accounts),('Ledger',ledger),('Reviews',reviews),('SaleMonths',monthly)]:
        assert rows
        results['files'][name+'.csv']=keep(name+'.csv',table(rows),mode=='save')
    print(keep('Results.json',encoded(results),mode=='save'),tests)

if __name__=='__main__':
    assert sys.argv[1] in ('seal','save','verify')
    main(sys.argv[1])
