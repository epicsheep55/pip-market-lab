"""Post-score audit of attribution, repeated positions and the 100-sale clock.

Read only frozen tables. Do not simulate another rule or modify a result.
"""
from collections import Counter
import csv
from datetime import datetime, UTC
import json
from freeze import HERE, digest, require, verify


def rows(filename):
    with (HERE/filename).open(encoding='ascii',newline='') as f:
        for r in csv.DictReader(f):
            if r['scenario']=='standard' and not r['omitted']:
                yield r


def time(t):
    return datetime.fromtimestamp(int(t),UTC).isoformat()


def identity(t):
    return tuple(t[k] for k in ('symbol','entry','exit','stake','extensions','net','extension_delta'))


def calculate(group):
    cases = {(r['window'],r['rule']):r for r in rows('cases.csv') if r['group']==group}
    cand = cases['full','renew']
    movements = [t for t in rows('trades.csv') if t['group']==group and t['rule']=='renew']
    ledger = [t for t in movements if t['window']=='full']
    continued = [t for t in ledger if int(t['extensions'])]
    extra, profit = Counter(),Counter()
    for t in ledger:
        profit[t['symbol']] += int(t['net'])
        if int(t['extensions']):
            extra[t['symbol']] += int(t['extension_delta'])
    for sym in profit:
        extra[sym] += 0
    require(sum(profit.values())==int(cand['net']) and sum(extra.values())==int(cand['extension_delta']),
            'asset contributions')
    require(len(continued)==int(cand['extended_sales']), 'extended count')
    biggest = max(ledger,key=lambda t:int(t['net']))
    gain = max(continued,key=lambda t:int(t['extension_delta']))
    duplicates = [t['window'] for t in movements if identity(t)==identity(biggest)]
    comparisons = []
    for period in sorted(duplicates):
        r = cases[period,'renew']
        require(int(r['net'])-int(biggest['net'])==int(r['without_sale']), 'same largest sale')
        comparisons.append(dict(window=period,net=int(r['net']),without_identical_best=int(r['without_sale'])))
    first100 = ledger[:100]
    require(len(first100)==100, '100 sales')
    t0 = int(datetime.fromisoformat(cand['start']+'-01').replace(tzinfo=UTC).timestamp())
    hours = (int(first100[-1]['exit'])-t0)//3600
    count = sum(int(t['extensions']) for t in first100)
    require(count == int(cand['renewals_to_100']) and cand['close_100']==first100[-1]['exit'],'clock')
    fixed = int(cases['full','fixed']['close_100'])
    return dict(sales=len(ledger),effective_extensions=sum(int(t['extensions']) for t in ledger),
                renewed_positions=len(continued),net_by_symbol=dict(profit),extension_delta_by_symbol=dict(extra),
                all_extension_delta=sum(extra.values()),highest_sale=biggest,
                identical_highest_sale_windows=comparisons,highest_extension_gain=gain,
                renewal_review_utc=[time(v['decision']) for v in rows('renewals.csv') if
                    v['window']=='full' and v['group']==group and v['entry']==biggest['entry']
                    and v['effective']=='1'],
                clock=dict(close_100=time(cand['close_100']),fixed_close_100=time(fixed),
                           extra_hours_vs_fixed=(int(cand['close_100'])-fixed)//3600,
                           from_start_hours=hours,extensions_through_100=count,
                           illustrative_timer_only_hours=10195+96*count,
                           ordinary_no_renewal_hours=10195))


if __name__=='__main__':
    proof = json.loads((HERE/'receipt.json').read_bytes())['sealed']['files']
    for filename, row in proof.items():
        require(digest(HERE/filename)==row['sha256'],filename)
    result = {group:calculate(group) for group in ('majors','solana')}
    result.update(purpose='Post-score dollar attribution and overlap check only',
                  input=digest(HERE/'receipt.json'),reader=digest(HERE/'attribution.py'))
    print(verify('attribution.json',result,create=True))
