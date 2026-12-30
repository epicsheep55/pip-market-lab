"""Reprice two prespecified alternatives from sealed packets. No network or submission."""
from decimal import Decimal as D, localcontext, ROUND_DOWN
from pathlib import Path
import runpy,json
HERE=Path(__file__).resolve().parent
s=runpy.run_path(str(HERE/'screen.py'))
need,sha=s['need'],s['sha']
def cash(x):return format(x.quantize(D('0.000001')),'f')
def apply(opening,ending,rule,account,fee):
    bps=D(fee)/10000
    initial=D(40000 if account=='large' else 8)
    symbol=opening['picks'][rule]
    row=dict(selection=rule,case=account,symbol=symbol,start=cash(initial),per_side_bps=fee,
             entry_cost='0.000000',estimated_cash=cash(initial),modeled_shares='0',unpriced=False,
             net='0.000000',end=cash(initial),without_single_winner=cash(initial),cash_control=cash(initial))
    if account=='capped':
        row['status']='80 cents below $1 minimum'
        return row
    if not symbol:
        row['status']='no qualifying selection'
        return row
    x=next(t for t in opening['rows'] if t['symbol']==symbol)
    need(x['accepted'],'Selection not supported')
    a,b=D(x['ask']),D(x['bid'])
    if account=='large':
        qty=min(D(3900)/a,D(x['ask_size'])).quantize(D('0.000001'),rounding=ROUND_DOWN)
        gross=qty*a
    else:
        qty=D(1)/a
        gross=D(1)
    if gross<1 or qty>x['ask_size']:
        row.update(status='below minimum or too large for observed size')
        return row
    buy=gross*(1+bps)
    need(buy<initial and (account=='one_dollar' or buy<=initial/10),'Purchase ceiling')
    left=initial-buy
    row.update(entry_cost=cash(buy),estimated_cash=cash(left),modeled_shares=format(qty,'f'),ask=x['ask'],gross=cash(gross),
               break_even_bid=format(gross*(1+bps)/(qty*(1-bps)),'.10f'),entry_mid=format((a+b)/2,'f'))
    y=next(t for t in ending['rows'] if t['symbol']==symbol)
    if not y['accepted'] or s['clock'](y['source_utc'])<=s['clock'](opening['seen']) or qty>y['bid_size']:
        row.update(status='unpriced exit',unpriced=True,net=None,end=None,without_single_winner=None,
                   explanation=y['reason'] if not y['accepted'] else 'check bid size or timing')
        return row
    buyback,offer=D(y['bid']),D(y['ask'])
    sale=qty*buyback
    credit=sale*(1-bps)
    ending_cash=left+credit
    net=ending_cash-initial
    mid=qty*((buyback+offer)/2-(a+b)/2)
    crossing=qty*((a-b)+(offer-buyback))/2
    charges=(gross+sale)*bps
    need(abs(mid-crossing-charges-net)<D('1e-30'),'Cost breakdown')
    row.update(status='illustrative round trip',bid=y['bid'],net=cash(net),end=cash(ending_cash),
               sale_credit=cash(credit),fees=cash(charges),crossing=cash(crossing),
               midpoint_change=cash(mid),before_fees=cash(sale-gross),
               without_single_winner=cash(min(initial,ending_cash)))
    return row

def calculate():
    with localcontext() as ctx:
        ctx.prec=44
        a=s['select']()
        need(a==s['load']('Selection.json'),'The fixed selection changed')
        b=s['inspect'](s['load']('Exit.json'),'exit')
        elapsed=s['clock'](b['seen'])-s['clock'](a['seen'])
        need(780*10**9<=elapsed<=1020*10**9,'Receipt separation')
        rows=[apply(a,b,r,f,z) for r in ('all','tagged') for f in ('capped','one_dollar','large') for z in (5,20)]
        return dict(research_only=True,orders=0,scope='IEX illustration only. No fills verified.',duration_ns=elapsed,
                    entry=a['seen'],exit=b['seen'],picks=a['picks'],same_exposure=a['picks']['all'] is not None and a['picks']['all']==a['picks']['tagged'],
                    exit_counts=b['counts'],exit_passed=b['passed'],rows=rows,exit_sha256=sha(HERE/'Exit.json'),selection_sha256=sha(HERE/'Selection.json'))
if __name__=='__main__':print(json.dumps(calculate(),sort_keys=True,indent=2))
