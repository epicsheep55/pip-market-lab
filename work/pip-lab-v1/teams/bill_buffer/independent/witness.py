"""Descriptive audit of the locked paths, added after scoring. No policy changes."""
from review import all_cases, fmt, save, Q, BILL

def snapshot():
    output = {}
    for (start, omit, cost, policy), (s, records, trades) in all_cases().items():
        if omit!='none' or policy=='current':
            continue
        opening = next(r['net'] for day, r in records.items() if day.startswith(f'{start-1}-12'))
        spending = {day:r for day,r in records.items() if day >= str(start)}
        minimum = min(spending, key=lambda day:spending[day]['net'])
        last = list(spending.values())[-1]
        assert len(spending) == s['owed']
        assert last['net'] == last['cash'] + last['receivable'] + last['claims']
        year_ends = {day:fmt(r['net']) for day, r in spending.items() if day[5:7]=='12'}
        incidents = {}
        for day, row in spending.items():
            if day not in ('2021-03-31', '2022-05-31', '2025-12-31',s['first']):
                continue
            previous = list(records.values())[list(records).index(day)-1]
            assert previous['cash'] + previous['receivable'] + row['dividends'] == row['cash_before_bill']
            incidents[day] = {
                'previous_cash':fmt(previous['cash']),
                'previous_sales_settled':fmt(previous['receivable']),
                'sales_settlement':previous['settlement'],
                'eligible_dividends':fmt(row['dividends']),
                'deadline_cash':fmt(row['cash_before_bill']),
                'paid':row['paid'],
                'pending_dividends':fmt(row['claims']),
                'new_sales_due':fmt(row['receivable']),
                'new_settlement':row['settlement'],
            }
        output[f'{start}/{cost}/{policy}'] = dict(
            opening=fmt(opening),
            below_opening=sum(r['net'] < opening for r in spending.values()),
            net_low=fmt(spending[minimum]['net']), net_low_day=minimum,
            deficit_at_low=fmt(opening-spending[minimum]['net']),
            spending_period_end=fmt(last['net']),
            after_final_bill_free_cash=fmt(last['cash']),
            redemption_and_claims_due=fmt(last['receivable']+last['claims']),
            annual_net=year_ends, deadlines=incidents,
            spending_loss_months=sum(r['gain'] < 0 for r in spending.values()),
            spending_4k_months=sum(r['gain'] >= BILL for r in spending.values()),
        )
    save('Witness.json',output)
    return output

if __name__=='__main__':
    for key, item in snapshot().items():
        if key.endswith('two'):
            print(key, item)
