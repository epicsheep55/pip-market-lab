"""Reconcile Hold inventory with after-fee Fixed credits, using exact fractions."""
import calendar
import csv
from decimal import Decimal
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[3] / 'pulse33' / 'robustness'
PINS = {'Settled.csv':'988506593e0e9035ea928bb848fe13c9fc6ce45489bdf46e15f854a813c117e6',
        'Months.csv':'6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71'}
NAMES = ('BNB','BTC','ETH')
RATES = {'Base':F(2,1000),'Stress':F(5,1000)}
CALENDAR = [(y,m) for y in range(2020,2027) for m in range(1,13) if (y,m)<=(2026,11)]
ENDS = [f'{y}-{m:02}-{calendar.monthrange(y,m)[1]:02}' for y,m in CALENDAR]
TOL = F(1,1_000_000)


def verify(ok, problem):
    if not ok:
        raise ValueError(problem)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def show(value, places=2):
    return format(Decimal(value.numerator)/value.denominator, f'.{places}f')


def subset(name):
    path = SOURCE/name
    verify(sha(path)==PINS[name],name+' changed')
    with path.open(newline='',encoding='utf-8-sig') as src:
        return [r for r in csv.DictReader(src) if r['span']=='Long' and F(r['budget_usd'])==40000
                and r['strategy'] in ('Hold','Fixed')]


def unique(rows,fields):
    index = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        verify(key not in index, f'duplicate {key}')
        index[key] = row
    return index


def main():
    verify(sys.version_info[:2]==(3,12),'Python 3.12 required')
    sales = subset('Settled.csv')
    monthly = unique(subset('Months.csv'),('cost','strategy','month'))
    lots = unique([s for s in sales if s['strategy']=='Hold'],('cost','name'))
    fixed = unique([s for s in sales if s['strategy']=='Fixed'],('cost','exit','name'))
    verify(len(lots)==6 and len(fixed)==498 and len(monthly)==332, 'incomplete records')
    for trade in sales:
        rate = RATES[trade['cost']]
        debit,credit = F(trade['debit']),F(trade['credit'])
        verify(credit-debit==F(trade['net']) and F(trade['units'])>0,'net amount')
        verify(abs(rate*(debit/(1+rate)+credit/(1-rate))-F(trade['fees']))<=TOL,'trade costs')
    out, trail, residuals = {}, [], []
    unit_gross = {}
    for cost,rate in RATES.items():
        basis = {coin:F(lots[cost,coin]['debit']) for coin in NAMES}
        sizes = {coin:F(lots[cost,coin]['units']) for coin in NAMES}
        idle = 40000-sum(basis.values())
        verify(all(lots[cost,coin]['entry']=='2020-01-02' and lots[cost,coin]['exit']==ENDS[-1]
                   for coin in NAMES),'Hold dates')
        previous_fixed = F(40000)
        for day in ENDS:
            period = day[:7]
            prices, marks = {}, {}
            changes = []
            for coin in NAMES:
                sale = fixed[cost,day,coin]
                verify(sale['entry']==period+'-02','Fixed dates')
                price = F(sale['credit'])/F(sale['units'])
                gross = price/(1-rate)
                verify(gross==unit_gross.setdefault((day,coin),gross),'different pre-fee price')
                prices[coin], marks[coin] = price,price*sizes[coin]
                changes.append(F(sale['net']))
                if day==ENDS[-1]:
                    verify(abs(marks[coin]-F(lots[cost,coin]['credit']))<=TOL, 'terminal sale mismatch')
            previous_fixed += sum(changes)
            fixed_row = monthly[cost,'Fixed',period]
            verify(abs(previous_fixed-F(fixed_row['cash_usd']))<=TOL and int(fixed_row['open_positions'])==0,
                   'Fixed cash mismatch')
            open_net = sum(marks.values())
            total = idle + open_net
            m = monthly[cost,'Hold',period]
            verify(int(m['open_positions'])==(0 if day==ENDS[-1] else 3),'unexpected position count')
            verify(abs(F(m['cash_usd'])-(total if day==ENDS[-1] else idle))<=TOL,'cash mismatch')
            gap = abs(total-F(m['liquidation_usd']))
            verify(gap<=TOL,'month valuation mismatch')
            residuals.append(gap)
            trail.append({'cost':cost,'date':day,'net_mark_or_final_proceeds':show(open_net,8),
                          'rebuilt_value':show(total,8),'source_value':show(F(m['liquidation_usd']),8),
                          'absolute_residual':show(gap,12)})
            if day=='2021-04-30':
                largest = max(NAMES,key=lambda coin:marks[coin]-basis[coin])
                out[cost] = {'cash':show(idle),'net_mark':show(open_net),'net_value':show(total),
                    'largest_gain_asset':largest,
                    'keeping_largest_original_debit_idle':show(total-marks[largest]+basis[largest]),
                    'holdings':{coin:{
                        'units':show(sizes[coin],8),'net_sale_per_unit':show(prices[coin],10),
                        'net_mark':show(marks[coin]),'basis':show(basis[coin]),'gain':show(marks[coin]-basis[coin]),
                        'share_of_investments_pct':show(100*marks[coin]/open_net),
                        'share_of_total_pct':show(100*marks[coin]/total),
                        'share_of_gain_pct':show(100*(marks[coin]-basis[coin])/(total-40000))}
                        for coin in NAMES}}
    verify(len(unit_gross)==249 and len(residuals)==166,'calendar coverage')
    return {'source_sha256':PINS,'design_sha256':sha(HERE/'Design.md'),'script_sha256':sha(Path(__file__)),
            'calendar_months':len(ENDS),'matched_hold_months_both_costs':len(trail),
            'matched_fixed_months_both_costs':len(trail),'fixed_net_unit_prices':len(fixed),
            'distinct_asset_months':len(unit_gross),'hold_lots_both_costs':len(lots),
            'largest_absolute_residual_usd':show(max(residuals),12),'all_exact':max(residuals)==0,
            'april_2021':out,'ledger':trail}


if __name__=='__main__':
    print(json.dumps(main(),indent=2,sort_keys=True))
