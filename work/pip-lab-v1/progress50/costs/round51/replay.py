"""One account. The selected dates and symbols enter as immutable observations."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
quote = run_path(str(HERE/'efficiency/entry.py'))['quote']
sell = run_path(str(HERE/'reversal/exit.py'))['sell']
summarize = run_path(str(HERE/'separation/ledger.py'))['summarize']
MAX = D('.62')


def shift(t, hours):
    return (datetime.fromisoformat(t) + timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%MZ')


def replay(window, feed, micro, choices, bars, rules, end):
    key = dict(window=window, feed=feed, micro=micro)
    reviews, sales = [], []
    cash, outstanding = D(8), D(0)
    pending = None
    problem = ''

    def settle(t):
        nonlocal pending, cash, outstanding
        if pending and pending['exit'] < t:
            cash += pending['credit']
            pending['settled'] = cash
            sales.append(pending)
            pending = None
            outstanding = D(0)

    for t in sorted(t for f, t in choices if f == feed and t < end):
        settle(t)
        s = choices[feed, t]
        event = dict(**key, decision=t, symbol=s)
        row = dict(**event, status='', available=cash, cap='', close_units='', open_units='', refusal='')
        reviews.append(row)
        forced = ('blank' if not s else 'busy' if pending else 'late' if shift(t, 25) >= end else '')
        if forced:
            row['status'] = forced
            continue
        cap = row['cap'] = min(MAX, cash / 10)
        entry = shift(t, 1)
        for side, hour in [('close', shift(t, -1)), ('open', entry)]:
            price = bars.get((feed, s, hour), {}).get(side)
            order, refusal = quote(price, rules[s], cap, micro)
            if order is None:
                if refusal == 'price':
                    problem = f'missing or invalid {side} at {hour}'
                    row['status'] = 'missing'
                else:
                    row.update(status=side, refusal=refusal)
                break
            row[side+'_units'] = order['units']
        if problem:
            break
        if not order:
            continue
        assert not pending and not outstanding and order['debit'] <= cap <= cash / 10
        outstanding = order['debit']
        cash -= outstanding
        try:
            sold = sell(bars, feed, s, entry, order, rules[s], micro)
        except ValueError as exc:
            row['status'] = 'unresolved'
            problem = f'{s} entry {entry}, {exc}'
            break
        assert entry <= sold['exit'] <= shift(t, 25) < end
        pending = dict(**event, entry=entry, **order, **sold, cap=cap)
        row['status'] = 'bought'

    settle(end)
    assert pending is None
    counts = Counter(r['status'] for r in reviews)
    diagnostics = summarize(sales)
    assert diagnostics['cash'] == cash + outstanding
    assert counts['bought'] == len(sales)
    assessed = [r for r in reviews if r['cap'] != '']
    tight = [r for r in assessed if r['cap'] < MAX]
    account = dict(**key, **diagnostics, missing=counts['missing'], unresolved=counts['unresolved'],
                   refused_close=counts['close'], refused_open=counts['open'], problem=problem,
                   remaining_cash=cash, outstanding_debit=outstanding, reviews=len(reviews),
                   blank=counts['blank'], busy=counts['busy'], late=counts['late'],
                   assessed=len(assessed), tight=len(tight), first_tight=tight[0]['decision'] if tight else '',
                   min_cap=min((r['cap'] for r in assessed), default=''),
                   last_entry=sales[-1]['entry'] if sales else '')
    if problem:
        for field in ('cash','no_best','no_asset','no_zec'):
            account[field] = None
    return account, reviews, sales
