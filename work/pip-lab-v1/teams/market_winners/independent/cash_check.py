"""Independent accounting tests for uninterrupted wealth and scheduled payments."""
from decimal import Decimal as D, getcontext
from statistics import median

getcontext().prec = 44
START = D(40000)
PAY = D(4000)


def exact_cash_check(saving, balance, n_paid):
    """Split checks into profit during spending and already-saved wealth consumed."""
    payments = n_paid * PAY
    earned = balance + payments - saving
    prior_used = saving - balance
    assert abs(earned + prior_used - payments) < D('1e-26')
    return earned, prior_used


def payments_summary(records, count):
    """Each record contains saved wealth, after-spending balance and payments count."""
    full = [(s,b,n) for s,b,n in records if n == count]
    held = sum(b >= s for s,b,_ in full)
    eroded = [(s,b,n) for s,b,n in full if b < s]
    most_paid = max(n for _,_,n in records)
    assert len(full) == held + len(eroded)
    amounts = [exact_cash_check(*row) for row in full]
    return {
        'count': len(records),
        'all_paid': len(full),
        'all_paid_keep_launch': sum(b >= START for _,b,n in full),
        'all_paid_keep_savings': held,
        'all_paid_below_savings': len(eroded),
        'all_paid_median_during_spending_gain': float(median(x for x,_ in amounts)) if amounts else None,
        'all_paid_median_saving_drop_signed': float(median(y for _,y in amounts)) if amounts else None,
        'all_paid_biggest_saving_drop': float(max(s-b for s,b,_ in eroded)) if eroded else None,
        'median_payments': float(median(n for _,_,n in records)),
        'max_payments': most_paid,
        'with_max_payments': sum(n == most_paid for _,_,n in records),
        'end_below_launch': sum(b < START for _,b,_ in records),
        'median_end': float(median(b for _,b,_ in records)),
    }


def test_payments():
    records = [(D(52000),D(40000),3), (D(46000),D(48000),3), (D(43500),D(31999),0)]
    a = payments_summary(records,3)
    assert a['all_paid'] == 2 and a['all_paid_keep_savings'] == 1
    assert a['all_paid_keep_launch'] == 2 and a['end_below_launch'] == 1
    assert a['all_paid_median_during_spending_gain'] == 7000
    assert a['all_paid_median_saving_drop_signed'] == 5000
    assert a['all_paid_biggest_saving_drop'] == 12000
    b = payments_summary(records,4)
    assert b['all_paid'] == 0 and b['all_paid_median_during_spending_gain'] is None
    assert b['max_payments'] == 3 and b['with_max_payments'] == 2
    return {'savings_split': 'passed', 'empty_success_set': 'passed'}
