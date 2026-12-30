"""In-memory accounting tests after scoring. These are not empirical observations."""
from review import check_locks, load_inputs, run, RATES, Q, BILL, fmt, save

def checks():
    check_locks()
    source = load_inputs()
    dates, names, factors, payouts, settlement = source
    changed_marks = factors.copy()
    for k in names[2021].values():
        changed_marks[2021,k,2] *= Q(101,100)
    shifted = payouts.copy()
    shifted[2025,12] = [(k, '2025-12-30' if pay=='2025-12-31' else pay, q)
                        for k,pay,q in payouts[2025,12]]
    synthetic_mark = (dates, names, changed_marks, payouts, settlement)
    synthetic_pay = (dates, names, factors, shifted, settlement)
    feb, mar, terminal = '2021-02-26', '2021-03-31', '2025-12-31'
    result = {}
    for cost in RATES:
        for mode in ['previous', 'two', 'current']:
            _, actual, _ = run(source, 2021, 'none', cost, mode)
            _, perturbed, _ = run(synthetic_mark, 2021, 'none', cost, mode)
            assert actual[dates[2021][1]] == perturbed[dates[2021][1]]
            same_units = actual[feb]['sale_units'] == perturbed[feb]['sale_units']
            same_sales = actual[feb]['receivable'] == perturbed[feb]['receivable']
            assert same_units == (mode != 'current')
            assert same_sales == (mode == 'current')
            assert actual[feb]['settlement'] == '2021-03-02'
            result[f'{cost}/{mode}/changed_February_close'] = dict(
                same_sale_quantity=same_units, same_proceeds=same_sales)
            if mode == 'previous':
                row = actual[mar]
                assert not row['paid'] and row['cash_before_bill'] < BILL <= row['cash_before_bill'] + row['receivable']
                assert row['settlement'] == '2021-04-05'
                result[f'{cost}/March_one_bill_miss'] = {
                    'cash':fmt(row['cash_before_bill']),
                    'cash_including_ineligible_sale':fmt(row['cash_before_bill']+row['receivable']),
                    'settles':row['settlement']}
        _, actual, _ = run(source, 2022, 'none', cost, 'two')
        _, perturbed, _ = run(synthetic_pay, 2022, 'none', cost, 'two')
        assert all(row == perturbed[day] for day, row in actual.items() if day != terminal)
        before, after = actual[terminal], perturbed[terminal]
        diff = after['cash_before_bill'] - before['cash_before_bill']
        assert diff == before['claims'] > 0 and not after['claims'] and after['net'] == before['net']
        result[f'{cost}/synthetic_one_day_earlier_dividend'] = {
            'added_eligible_cash':fmt(diff),'unchanged_net':True}
    save('Challenges.json',result)
    print('Verified', len(result), 'accounting checks')

if __name__=='__main__':
    checks()
