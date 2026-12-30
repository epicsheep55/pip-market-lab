"""Read-only paper positions at two fixed public snapshots."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import runpy

P=Path(__file__).resolve().parent
B=runpy.run_path(str(P/'basis.py'))
X=runpy.run_path(str(P/'stop_gap/exit.py'))
cents=B['cents']
money=B['fixed_cents']
must=B['require']


def position(earlier,a,b,reason,mode,bps):
    amount=F(earlier['quantity'])
    if amount==0:
        must(earlier['entry_cost'] is None,'unexpected_debit')
        return {**earlier,'status':'no_entry','sold':'0','residual':'0','proceeds':None,
                'pnl':None,'levels_used':0,'weighted_impact_bps':None,'worst_bid':None,
                'cap_ok':False,'gross':None,'fee':None}
    must(a['issue'] is None and amount<=F(a['point']['ask_size']),'entry_not_covered')
    must(cents(earlier['entry_cost'])>0,'invalid_debit')
    bids=[] if reason else b['bids']
    sale=X['sweep'](bids,quantity=earlier['quantity'],step=earlier['step'],fee_bps=bps,
                    minimum=earlier['minimum'],top_only=mode=='top')
    if reason:
        sale['reason']=reason
    sold=F(sale['sold'])
    remaining=F(sale['residual'])
    must(0<=sold<=amount and sold+remaining==amount,'inventory')
    closed=sale['status']=='closed'
    must(closed==(remaining==0),'status')
    if sold:
        must(not reason and sale['cap_ok'] is True and sale['status'] in ('closed','partial'),'unsupported_fill')
        best=F(bids[0][0])
        gross=F(sale['gross'])
        must(100*F(sale['worst_bid'])>=99*best and 100*gross>=99*best*sold,'price_limit')
        must(gross>=F(earlier['minimum']) and 0<=F(sale['weighted_impact_bps'])<=100,'sale_minimum')
        must(cents(sale['proceeds'])==int(gross*100*(10000-bps)/10000),'sale_credit')
    else:
        must(sale['status']=='open' and sale['proceeds'] is None and
             sale['gross'] is None and sale['fee'] is None,'no_sale')
    pnl=money(cents(sale['proceeds'])-cents(earlier['entry_cost'])) if closed else None
    return {**earlier,**sale,'pnl':pnl}


def account(plan,left,right,reasons,mode):
    rows=[position(r,left[r['market']],right[r['market']],reasons[r['market']],mode,plan['fee_bps'])
          for r in plan['entries']]
    debit=sum(cents(r['entry_cost']) for r in rows if r['entry_cost'] is not None)
    credit=sum(cents(r['proceeds']) for r in rows if r['proceeds'] is not None)
    cash=plan['capital_usd']*100-debit+credit
    full=[r for r in rows if r['status']=='closed']
    partial=sum(r['status']=='partial' for r in rows)
    unpriced=sum(F(r['residual'])>0 for r in rows)
    entries=sum(r['status']!='no_entry' for r in rows)
    must(entries==len(full)+unpriced and debit==cents(plan['entry_debit_usd']),'cash_integrity')
    return dict(capital_usd=money(plan['capital_usd']*100),allocation_pct=plan['allocation_pct'],
                fee_bps_each_side=plan['fee_bps'],mode=mode,cap_per_asset_usd=plan['cap_usd'],
                paper_entries=entries,paper_sales=len(full)+partial,full_exits=len(full),
                partial_exits=partial,unpriced_positions=unpriced,no_entries=len(rows)-entries,
                cash_control_usd=money(plan['capital_usd']*100),
                entry_debit_usd=money(debit),cash_before_sales_usd=plan['cash_after_entries_usd'],
                exit_credit_usd=money(credit),remaining_cash_usd=money(cash),
                closed_only_pnl_usd=money(sum(cents(r['pnl']) for r in full)) if full else None,
                portfolio_pnl_usd=None if unpriced else money(credit-debit),
                ending_value_usd=None if unpriced else money(cash),positions=rows)


def run(first,second,ledger):
    must(ledger==B['entries'](first),'earlier_ledger_changed')
    left=B['assessed'](first,'First')
    right=B['assessed'](second,'Second',ledger['targets'])
    reasons={m:B['pair'](left[m],right[m]) for m in B['MARKETS']}
    if not all(reasons.values()) and second['started_ns']<first['finished_ns']+900*B['N']:
        reasons={m:'early_second' for m in B['MARKETS']}
    facts=[]
    for m in B['MARKETS']:
        a,b=left[m],right[m]
        good=reasons[m] is None
        facts.append(dict(market=m,issue=reasons[m],earlier_ask=a.get('point',{}).get('ask'),
                          earlier_ask_size=a.get('point',{}).get('ask_size'),
                          later_bid=b.get('point',{}).get('bid'),later_bid_size=b.get('point',{}).get('bid_size'),
                          first_source_us=a.get('source_us'),second_source_us=b.get('source_us'),
                          first_age_ns=a.get('age_ns'),later_age_ns=b.get('age_ns'),
                          source_gap_us=b['source_us']-a['source_us'] if good else None,
                          receipt_gap_ns=b['seen_ns']-a['seen_ns'] if good else None,
                          retained_levels=len(b['bids']) if good else 0,stop_reason=b.get('stop_reason')))
    trials=[]
    for plan in ledger['plans']:
        top,depth=[account(plan,left,right,reasons,mode) for mode in B['MODES']]
        for a,b in zip(top['positions'],depth['positions']):
            must(a['entry_cost']==b['entry_cost'] and a['quantity']==b['quantity'],'different_lot')
            must(F(a['sold'])<=F(b['sold']) and F(a['residual'])>=F(b['residual']),'inventory_changed')
        trials.extend((top,depth))
    return dict(research_only=True,orders=0,live_authority=False,venue='Bitstamp',currency='USD',
                first_usable=sum(not x['issue'] for x in left.values()),
                later_usable=sum(not x['issue'] for x in right.values()),
                matched_markets=sum(not issue for issue in reasons.values()),
                entry_source='Earlier displayed ask, no deeper buys.',
                exit_source='Same lot and later book. Top or up to 32 displayed levels, both allow partial sales.',
                risk='Later bid impact within 1% per price and volume weighted before fees. No fill assurance.',
                accounting='Cases are alternatives. Fees are estimates. Partial proceeds count once and residuals stay unpriced.',
                observations=facts,cases=trials)


def simulate():
    end=B['read']('End.json')
    stamp=B['read']('EntryFreeze.json',end['entry_freeze_sha256'])
    must(stamp['trial_sha256']==sha256((P/'Freeze.json').read_bytes()).hexdigest(),'trial_changed')
    first=B['read']('FirstBook.json',stamp['first_sha256']) if stamp['first_sha256'] else None
    ledger=B['read']('Entries.json',stamp['entries_sha256'])
    second=B['read']('SecondBook.json',end['second_sha256']) if end['second_sha256'] else None
    return run(first,second,ledger)


if __name__=='__main__':
    print(B['encode'](simulate()).decode('ascii').strip())
