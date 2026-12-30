"""Compare independently sealed results to PIP-213 lead tables, no network I/O."""
import csv,sys
from collections import Counter
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime,UTC
from email.utils import parsedate_to_datetime
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from study_v2 import read,sha,saved,prepare,venues,down,sealdata,records
from reference import decimal
from supplement import lock
from math_check import COINS,SALES
parent=base.parent
lead=read(parent/'Summary.json')
own=read(base/'Summary.json')
grid=read(base/'Grid.json')
extra=read(base/'Extra.json')
baseline=read(base/'Baseline.json')
markets=venues(prepare())
errors=[]
count=Counter()

def compare(block,key,actual,expected,eps=0):
    count[block]+=1
    if isinstance(expected,F):
        ok=actual not in (None,'') and abs(F(actual)-expected)<=eps
    elif isinstance(expected,bool):
        ok=actual==expected or actual==str(expected)
    elif expected is None:
        ok=actual in (None,'')
    else:
        ok=actual==expected
    if not ok:
        errors.append([block,str(key),str(actual),str(expected)])

def check_rows():
    with (parent/'Sizing.csv').open(encoding='utf8',newline='') as f:
        records=list(csv.DictReader(f))
    observed=set()
    expected={(v,s,str(c)) for v,d in grid.items() for s in d for c in range(42,63)}
    for row in records:
        venue,asset,cents=row['venue'],row['base'],row['cents']
        v={'kucoin':'KuCoin','kraken':'Kraken'}[venue]
        k=(v,asset,cents)
        assert k not in observed and k in expected
        observed.add(k)
        values=grid[v][asset][cents]
        other=extra[v][asset]['cent_grid'][cents]
        m=markets[v][asset]
        t=F(cents)/100
        cash=F(values['left'])
        incurred=F(values['cost'])
        before=F(values['buygross'])
        q=F(values['q'])
        at_bid=F(values['now'])
        lower=F(values['stress'])
        buytest=F(values['lastval']) if m.qstep else before
        saletest=F(values['lastval']) if m.qstep else at_bid
        droptest=F(values['lastdrop']) if m.qstep else lower
        flags=[('base',values['q_ok']),('buy-value',buytest>=m.minvalue),
               ('ask-value',before>=m.minvalue),('sale-value',values['check_current']),
               ('stress-value',values['check_drop'])]
        flags='|'.join(label for label,ok in flags if not ok)
        result={'venue':v.lower(),'base':asset,'cents':F(cents),'qty':q,'base_ok':values['q_ok'],
                'zero_fee_qty':down(t/m.ask,m.step),'zero_fee_base_ok':other['zero_fee_base_ok'],
                'funds':F(values['funds']) if values['funds'] else None,'funds_ok':values['fund_gate'],
                'entry_gross':before,'entry_test_value':buytest,'entry_value_ok':buytest>=m.minvalue,
                'entry_fee':incurred-before,'entry_cost':incurred,'cash_left':cash,'cash_left_pct':cash/t*100,
                'bid_gross':at_bid,'sale_test_value':saletest,'sale_value_ok':values['check_current'],
                'sale_fee':at_bid-F(values['sale']),'sale_net':F(values['sale']),
                'sale_recovered':cash+F(values['sale']),'bid_15':F(values['lower_bid']),
                'last_15':F(values['lower_last']),'stress_gross':lower,'stress_test_value':droptest,
                'stress_value_ok':values['check_drop'],'stress_fee':lower-F(values['drop_sale']),
                'stress_net':F(values['drop_sale']),'stress_recovered':cash+F(values['drop_sale']),
                'roundtrip_loss':F(values['loss']),'ticket_allowance':F('0.001999')*t+F('0.000620'),
                'size_allowance':F('0.001999')*incurred+F('0.000620'),'under_allowance':other['whole_ok'],
                'under_size_allowance':other['deployed_ok'],'quantity_both_sides_and_stress':values['model'],
                'failures':flags,'ask_size_ok':values['ask_depth'],'bid_size_ok':values['bid_depth']}
        assert set(row)==set(result)
        for field,x in result.items():
            eps=F('0.000000000000000000000000000000000000000001') if field=='cash_left_pct' else 0
            compare('sizing_table',(k,field),row[field],x,eps)
            if cents=='62':
                compare('at_62',(k,field),lead['markets'][venue][asset]['at_62'][field],x,eps)
    assert observed==expected
    return len(observed)

def check_summary():
    for v,d in markets.items():
        for s in COINS:
            target=lead['markets'][v.lower()][s]
            src=own[v]['assets'][s]
            if s not in d:
                assert src['missing']
                compare('missing',(v,s),target,{'status':'no-pair-in-response','budgets_missing':21})
                continue
            m=d[s]
            for key,value in {'min_base_cost':F(src['min_outlay']),'min_base_value':F(src['min_gross_without_fee']),
                              'first_working_cent':src['first_ready_cents'],'passing_budgets':src['ready_count'],
                              'status':'priced'}.items():
                compare('market',(v,s,key),target[key],value)
            compare('market',(v,s,'price-bound'),target['max_ask_for_base_at_62c'],
                    F('0.62')/((1+m.fee)*m.minqty),F(1,10**40))
            compare('market',(v,s,'tick-bound'),down(F(target['max_ask_for_base_at_62c']),m.tick),F(extra[v][s]['tick_price_bound']))
            for key,value in {'active':m.active,'venue':v.lower(),'base':s,'ask':m.ask,'bid':m.bid,'last':m.last,
                              'ask_depth':m.askdepth,'bid_depth':m.biddepth,'max_base':m.maxqty,'max_quote':m.maxquote,
                              'min_base':m.minqty,'min_quote':m.minquote if m.qstep else None,'min_cost':m.minvalue,
                              'quote_step':m.qstep,'taker':m.fee,'step':m.step,'tick':m.tick}.items():
                compare('instrument',(v,s,key),target['instrument'][key],value)
    for index in (0,1):
        saved=baseline['later_Binance_fields'][f'field/{index}.json']
        target=lead['markets'][f'binance_{index}']
        for asset in COINS:
            compare('binance_floor',(index,asset),target['minimums'][asset],F(saved['minimum'][asset+'USDT']))
    x=own['transfer_checks']
    expect={'deposit_enabled':x['active_deposit'],'deposit_min_unknown':x['deposit_min_missing'],
            'disabled':x['disabled'],'lowest_enabled':x['cheapest_public_minima'],
            'min_fee_share_of_8_pct':F(x['lowest_withdrawal_fee_active'])*100/8,
            'min_over_8':x['min_withdrawal_over_8'],'min_withdraw_fee':F(x['lowest_withdrawal_fee_active']),
            'nonzero_rate':list(x['rates_above_zero']),'records':x['routes'],'withdraw_enabled':x['active_withdraw']}
    for k,val in expect.items():
        compare('funding',k,lead['funding'][k],val)
    with SALES.open(encoding='utf8',newline='') as f:
        source=list(csv.DictReader(f))
    for period,r in own['KuCoin']['calendar'].items():
        rows=[x for x in source if x['key']=='majors|11|'+period]
        results={'n':r['count'],'best_micros':r['best_micro'],'nominal_cash_change_micros':r['net_micro'],
             'original_low_micros':baseline['archived_schedule'][period]['cash_change_millionths'],
             'without_largest_micros':r['omit_best_micro'],'ending_cash_micros':8000000+r['net_micro'],
             'before_cost_micros':sum(int(x['base_0']) for x in rows),
             'original_standard_micros':sum(int(x['base_20'])-6200 for x in rows)}
        for k,val in results.items():
            compare('calendar',(period,k),lead['prior_fee_only'][period][k],val)
    for f in records:
        item=read(parent/(f+'.json'))
        compare('timing',f,lead['timing']['capture'][f],[item['start'],item['end'],parsedate_to_datetime(item['date']).isoformat()])
    ticker=datetime.fromtimestamp(read(parent/'kucoin_quotes.json')['time']/1000,UTC).isoformat()
    compare('timing','kucoin',lead['timing']['ticker_time_kucoin'],ticker)
    compare('timing','kraken',lead['timing']['ticker_time_kraken'],None)

def main():
    lockdata=read(base/'ExtraSeal.json')
    assert lock()==lockdata['sha256']
    leadseal=read(parent/'AnalysisSeal.json')
    for file,value in leadseal['inputs'].items():
        assert sha(parent/file)==value
    n=check_rows()
    for k,a in {'target_rows':294,'calculated':n,'absent':294-n}.items():
        compare('coverage',k,lead[k],a)
    check_summary()
    refs=['../Sizing.csv','../Summary.json','../AnalysisSeal.json','Extra.json','ExtraSeal.json','reconcile.py']
    return {'inputs_sha256':{p:sha(base/p) for p in refs},'computed_rows':n,
            'tolerances':'Exact except repeating cash percentages (1e-42) and price ceilings (1e-40).',
            'counts':dict(count),'comparisons':sum(count.values()),'differences':errors}

if __name__=='__main__':
    d=main()
    if errors:
        print('differences',len(errors),errors[:6])
    else:
        print(d['counts'],d['comparisons'])
        saved(base/'Match.json',d,sys.argv[1])

