"""Presentation arithmetic on sealed tables only. No strategy or qualification changes."""
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime
import json
import sys
from seal import HERE, check, digest, locked, record

RESULTS = HERE/'results'


def csv_rows(name):
    with (RESULTS/(name+'.csv')).open('r', encoding='ascii', newline='') as fp:
        yield from csv.DictReader(fp)


def standard(row):
    return row['rule'] == 'renew' and row['scenario'] == 'standard' and row['omitted'] == ''


def utc(text):
    return datetime.fromtimestamp(int(text), UTC).isoformat() if text else None


def event(t):
    return (t['symbol'], t['entry'], t['exit'], t['reason'], t['stake'], t['net'])


def description(t):
    if not t:
        return None
    return dict(symbol=t['symbol'], entry=utc(t['entry']), exit=utc(t['exit']),
                stake=int(t['stake']), net=int(t['net']), renewals=int(t['extensions']),
                hours=int(t['duration']), first_expiry_net=int(t['original_net']) if t['original_net'] else None,
                extension_delta=int(t['extension_delta']) if t['extension_delta'] else None)


def characterize(events, cases):
    # A new account at a calendar boundary can change admission, timing and size.
    full = events['full']
    resets = events['early']+events['late']
    seq = {event(t) for t in full}
    reset = {event(t) for t in resets}
    check(len(seq)==len(full) and len(reset)==len(resets), 'duplicate settlement')
    same = seq & reset
    gains, changes, by_asset = Counter(), Counter(), Counter()
    renewed = []
    for t in full:
        name = t['symbol']
        gains[name] += int(t['net'])
        by_asset[name] += 1
        if t['extension_delta']:
            changes[name] += int(t['extension_delta'])
            renewed.append(t)
    top = max(full, key=lambda t:int(t['net']), default=None)
    strongest = max(renewed, key=lambda t:int(t['extension_delta']), default=None)
    largest = min(renewed, key=lambda t:int(t['extension_delta']), default=None)
    check(sum(gains.values())==int(cases['full']['closed_net']), 'closed net by asset')
    check(len(renewed)==int(cases['full']['extended_sales']), 'extended sale count')
    if cases['full']['extension_delta']:
        check(sum(changes.values())==int(cases['full']['extension_delta']), 'delta by asset')
    status = {window:bool(row['unpriced_at']) for window,row in cases.items()}
    return dict(sales=len(seq), reset_sales=len(reset), same_sales=len(same),
                only_full=len(seq-same), only_resets=len(reset-same),
                priced_events_union=len(seq|reset), unresolved=status,
                counts_by_symbol=dict(by_asset), closed_net_by_symbol=dict(gains),
                first_expiry_difference_by_symbol_on_closed_sales=dict(changes),
                first_expiry_difference_closed=sum(changes.values()),
                most_profitable_closed_sale=description(top),
                most_profitable_repeated=event(top) in same if top else None,
                largest_extension_difference=description(strongest),
                smallest_extension_difference=description(largest),
                extension_positive=sum(int(t['extension_delta'])>0 for t in renewed),
                extension_negative=sum(int(t['extension_delta'])<0 for t in renewed),
                extension_zero=sum(int(t['extension_delta'])==0 for t in renewed))


def analyze():
    expected = json.loads((RESULTS/'receipt.json').read_bytes())['sealed']
    check(expected['code'] == locked(), 'source receipt')
    for name, details in expected['output'].items():
        check(digest(RESULTS/name) == details['sha256'], 'ledger receipt '+name)
    cases = defaultdict(dict)
    interrupted = Counter()
    for row in csv_rows('cases'):
        if standard(row):
            cases[row['group']][row['window']] = row
        if row['unpriced_at']:
            key = (row['group'],row['open_symbol'],utc(row['unpriced_at']))
            interrupted[key] += 1
    audit = {}
    for group in ('next','upper'):
        events = {label:[] for label in ('full','early','late')}
        for row in csv_rows('trades'):
            if row['group']==group and standard(row):
                events[row['window']].append(row)
        audit[group] = characterize(events, cases[group])
        exposure = [e for e in csv_rows('exposure')
                    if e['group']==group and standard(e) and e['window']=='full']
        for key,when in [('peak_open_share','peak_open_time'), ('sale_share','exit')]:
            eligible = [e for e in exposure if e[key]]
            peak = max(eligible, key=lambda e:float(e[key]), default=None)
            audit[group][key] = dict(symbol=peak['symbol'], utc=utc(peak[when]), share=float(peak[key]),
                                     stake=int(peak['stake']), idle_cash=int(peak['idle_cash']),
                                     value=int(peak['sale_value' if when=='exit' else 'peak_open_value'])) if peak else None
        counts = Counter(r['disposition'] for r in csv_rows('renewals')
                         if r['group']==group and standard(r) and r['window']=='full')
        check(sum(counts.values())==int(cases[group]['full']['renewal_reviews']), 'renewal dispositions')
        audit[group]['renewals_by_disposition'] = dict(counts)
    return dict(source=digest(RESULTS/'receipt.json'), code=digest(HERE/'readout.py'), standard=audit,
                interruptions=[dict(group=g,symbol=s,utc=t,paths=n)
                               for (g,s,t),n in sorted(interrupted.items())])


def synthetic():
    t = dict(symbol='A',entry='3600',exit='7200',reason='stop',stake='620000',net='10',
             duration='1',extensions='0',original_net='',extension_delta='')
    u = dict(t, entry='10800', exit='360000', duration='97', extensions='1', net='-4',
             original_net='3', extension_delta='-7')
    rows = dict(full=[t,u], early=[t], late=[dict(u,net='-5')])
    cases = {k:{'unpriced_at':''} for k in rows}
    cases['full'].update(closed_net='6',extended_sales='1',extension_delta='-7')
    result = characterize(rows, cases)
    check((result['same_sales'],result['priced_events_union'])==(1,3),'overlap')
    check(result['extension_negative']==1 and result['extension_zero']==0,'attribution')
    check(result['first_expiry_difference_closed']==-7 and result['most_profitable_repeated'],'delta')
    print('Synthetic overlap and first-expiry checks passed.')


if __name__ == '__main__':
    if sys.argv[1:]==['--synthetic']:
        synthetic()
    else:
        check(not sys.argv[1:], 'unexpected option')
        print(record(HERE/'readout.json',analyze(),True))
