"""Read sealed ledgers only. List all minimum dates at the published precision."""
from collections import defaultdict
from decimal import Decimal as D
import csv
from seal import ROOT, checked, verify, require, save_new, json_bytes, digest

verify()
checked(ROOT, 'Receipt.json')
def rows(name):
    with (ROOT / name).open(encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))

def money(n):
    return f'{n:.2f}'

history = defaultdict(list)
for r in rows('Months.csv'):
    history[r['case']].append(r)
orders = defaultdict(list)
for r in rows('Reductions.csv'):
    orders[r['case'],r['day']].append(r)

checks = {}
for case in rows('Cases.csv'):
    name = case['case']
    whole = history[name]
    dates = [r for r in whole if r['spending']=='1']
    opening = D(whole[-len(dates)-1]['net'])
    require(money(opening)==case['savings'], 'opening mismatch')
    liquid = min(D(r['cash_before_bill']) for r in dates)
    tied = [r['day'] for r in dates if D(r['cash_before_bill'])==liquid]
    lowest_net = min(dates, key=lambda r:D(r['net']))
    require(case['min_day'] in tied and case['min_available']==money(liquid),'invalid minimum')
    require(len(dates)==int(case['deadline_count']),'missing deadline')
    paid = 0
    for i,r in enumerate(whole):
        ds = orders.pop((name,r['day']),[])
        require(len(ds)==int(r['sales']), 'missing ticket')
        require(abs(sum(D(o['net']) for o in ds)-D(r['due']))<D('1e-12'), 'proceeds mismatch')
        if r['spending']=='1':
            can_pay = D(r['cash_before_bill'])>=4000
            require((4000 if can_pay else 0)==D(r['paid']), 'incorrect bill')
            paid += 4000*int(can_pay)
        if not ds:
            continue
        require(r['settlement']>r['day'] and (i==119 or r['settlement']<whole[i+1]['day']), 'settlement')
        if r['day'][5:7]!='12':
            expected = r['day'] if name.endswith('/one_close') else whole[i-1]['day']
            require(all(o['sizing_mark']==expected for o in ds), 'incorrect mark')
        for order in ds:
            qty = D(order['units_sold'])
            require(abs(qty+D(order['units_left'])-D(order['units_before']))<D('1e-20'),'units')
            require(abs(qty-D(order['units_before'])*D(order['fraction_sold']))<D('1e-20'),'fraction')
    require(paid==int(case['paid']), 'payment mismatch')
    checks[name] = dict(available=money(liquid), all_minimum_dates=tied, first_minimum=tied[0],
                        sealed_minimum_day=case['min_day'], first_differs=tied[0]!=case['min_day'],
                        lowest_net_day=lowest_net['day'], lowest_net=money(D(lowest_net['net'])),
                        lowest_vs_opening=money(D(lowest_net['net'])-opening),
                        months_below_opening=sum(D(r['net'])<opening for r in dates),
                        year_ends={r['day']:money(D(r['net'])) for r in dates if r['day'][5:7]=='12'})
require(not orders and len(checks)==24, 'unreconciled rows')
save_new('Audit.json',json_bytes(checks))
save_new('AuditReceipt.json',json_bytes({'files':{p:digest(ROOT/p) for p in ('Receipt.json','audit.py','Audit.json')}}))
checked(ROOT,'AuditReceipt.json')
print('24 cases, payments, unit reductions and settlement dates checked. Ties with a later minimum in the original summary',sum(r['first_differs'] for r in checks.values()))
