"""Verify reduced-turnover and control ledgers from the independently sealed calculations."""
import csv
import gzip
from itertools import groupby
from arithmetic import (BILL, CALENDAR, MONEY, NAMES, replay, rolling, summarize, total,
                        trade, windows)
from basket import BRIDGE, HOME, RATES, Z, equal, table
from compare import Check, dates_of, readkey
from rebuild import seal

FOLDER = BRIDGE/'partial'


def attributes(key, dates, rows):
    start,strategy,cost,pay,policy,shock,omit = key
    lag,holdings,cash,principal = False,(),MONEY,MONEY
    for r in rows:
        ym = r['month']
        fund = 'cash' if ym in dates else strategy
        sweep = 'hold'
        if r['n']>60 or (r['n']==59 and policy!='original'):
            sweep = 'full' if policy!='partial' or r['n']==len(rows) else 'partial'
        extra = (principal,r['ask']) if sweep=='partial' else (Z,Z)
        before = trade(ym,fund,cost,cash,holdings,lag,'hold',Z,Z)
        block = trade(ym,fund,cost,cash,holdings,lag,sweep,*extra)
        sell_gross = (block.volume + block.receipts + block.fees)/2
        spend = (block.volume - sell_gross)*(1+RATES[cost]) + block.buys
        proceeds = sell_gross*(1-RATES[cost]) - block.sales
        equal(proceeds - spend, block.receipts)
        prices = CALENDAR[ym][-1][1]
        exposure = sum((units * prices[s] for s,units in block.holdings),Z)
        reserve = exposure*RATES[cost] + len(block.holdings)
        equal(exposure - reserve + r['portfolio_cash'],r['closing'])
        r.update(omitted=int(ym in dates), target_refill=r['ask'], cash_before=before.cash,
                 sweep_sales=block.sales-before.sales,sweep_fees=block.fees-before.fees,
                 partial_symbol=block.symbol,partial_gross=block.sold,purchase_cost=spend,sale_proceeds=proceeds,
                 exposure=exposure,invested_cash=r['portfolio_cash'],exit_fees_reserved=reserve,
                 open_names=len(block.holdings),buy_session=(1 if block.buy_day==CALENDAR[ym][0][0] else 4)
                 if block.buy_day else '',max_below_supplied=r['peak_principal_gap'])
        holdings,lag,cash,principal = block.holdings,block.wait,r['portfolio_cash'],r['supplied']
    a = summarize(rows)
    worst_index = min(rolling(rows),key=lambda t:t[0])[1]
    used_for_bills = max(Z,a['paid']-a['income']-max(Z,a['spending_phase_gain']))
    a.update(earned=a['total_earned'],ending_assets=a['final_assets'],initial_reserve=a['seeded'],
             wealth_change=a['asset_change'],old_wealth_spent=used_for_bills,
             ending_principal_gap=a['principal_gap'],max_below_supplied=a['max_below_principal'],
             restocked=int(a['budget_at_end']>=BILL),first_gap=a['first_short'],first_bill_paid=a['first_paid'],
             spending_income=a['income'],spending_gain=a['spending_phase_gain'],current_funded=a['full_from_current'],
             spending_losses=sum(r['gain']<0 for r in rows[60:]),worst_year_start=rows[worst_index]['month'],
             worst_year_end=a['worst_rolling_end'],worst_year=a['worst_rolling_gain'],
             best_year=a['best_rolling_gain'],partial_tickets=a['sweep_count'],partial_under_25=a['sub25_count'],
             cash_only_sweeps=sum(bool(r['allocated']) and not r['sweep_sales'] for r in rows[:-1]),
             cost_of_buys=total(rows,'purchase_cost'),proceeds=total(rows,'sale_proceeds'))
    equal(a['gain'],a['proceeds']-a['cost_of_buys'])
    return a


def compare():
    seal()
    check = Check()
    main = {readkey(r):r for r in table(HOME/'Rebuilt.csv')}
    covered = {}
    original = {}
    for prior in table(FOLDER/'Prior.csv'):
        key = readkey(prior)
        assert key not in original and key in main
        h = replay(key)
        original[key] = h
        check.check('prior',key,prior,attributes(key,(),h),NAMES)
    seen = set()
    for actual in table(FOLDER/'Windows.csv'):
        strategy,pay,omit = actual['strategy'],int(actual['contribution']),actual['omit']
        key = ('2017-01',strategy,'standard',pay,'original','steady','none')
        block,amount = windows(original[key])[omit]
        assert key+(omit,) not in seen
        seen.add(key+(omit,))
        check.check('windows',key+(omit,),actual,dict(start=block[0],end=block[-1],gain=amount),
                    ('strategy','contribution','omit'))
    with gzip.open(FOLDER/'Months.csv.gz','rt',newline='',encoding='utf-8-sig') as stream:
        for key,group in groupby(csv.DictReader(stream),readkey):
            ref = key[:4]+('bridge',)+key[5:]
            dates = dates_of(main[ref])
            h = replay(key,dates)
            assert key not in covered and key[4] in ('partial','bridge')
            covered[key] = attributes(key,dates,h)
            for actual,ind in zip(group,h,strict=True):
                check.check('months',key+(ind['month'],),actual,ind,NAMES)
    seen = set()
    pairs = set()
    for actual in table(FOLDER/'Accounts.csv'):
        key = readkey(actual)
        assert key not in seen
        seen.add(key)
        check.check('accounts',key,actual,covered[key],NAMES)
    assert seen==covered.keys()
    for actual in table(FOLDER/'Pairs.csv'):
        key = readkey(actual|dict(policy='partial'))
        assert key not in pairs
        pairs.add(key)
        part,full = covered[key],covered[key[:4]+('bridge',)+key[5:]]
        saved = full['fees'] - part['fees']
        gain = part['gain'] - full['gain']
        out = dict(fees_saved=saved,turnover_reduction=full['turnover']-part['turnover'],
                   net_gain_difference=gain,gross_gain_difference=gain-saved,
                   change_in_bills_paid=part['paid']-full['paid'],full_count=full['full_bills'],
                   partial_count=part['full_bills'],full_gap=full['gap'],partial_gap=part['gap'],
                   ending_asset_difference=part['final_assets']-full['final_assets'],
                   full_drawdown=full['drawdown'],partial_drawdown=part['drawdown'],
                   full_loss=full['worst_year'],partial_loss=part['worst_year'])
        equal(gain,out['change_in_bills_paid']+out['ending_asset_difference'])
        check.check('pairs',key,actual,out,NAMES)
    assert check.rows=={'months':63936,'accounts':672,'pairs':336,'prior':48,'windows':36}
    refs = [FOLDER/n for n in ('Accounts.csv','Months.csv.gz','Prior.csv','Windows.csv','Pairs.csv')]
    check.finish('PartialAgreement.json',refs+[HOME/'Seal.json',HOME/'check_partial.py',HOME/'compare.py',
                 HOME/'check_partial.first.py',HOME/'PartialAgreement.first.json'],
                 dict(partial_tickets=sum(a['sweep_count'] for a in covered.values()),
                      small_partial_tickets=sum(a['sub25_count'] for a in covered.values()),
                      cash_only_sweeps_partial=sum(a['cash_only_sweeps'] for k,a in covered.items() if k[4]=='partial'),
                      cash_only_sweeps_bridge=sum(a['cash_only_sweeps'] for k,a in covered.items() if k[4]=='bridge'),
                      full_decline_exceeds_prior_wealth_spent=sum(a['opening_wealth_used']-a['old_wealth_spent']>1e-5
                                                               for a in covered.values())))


if __name__=='__main__':
    compare()
