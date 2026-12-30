"""Create a compact derived summary and dated comparison table from sealed results."""
import csv
from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
OUT = HERE / 'results'
sys.path.insert(0, str(HERE))
import study

def money(x):
    return round(x, 2)

def rows(name):
    raw = study.read(OUT / (name + '.csv'))
    assert study.sha(raw) == evidence['csv_sha256'][name]
    records = list(csv.DictReader(io.StringIO(raw.decode('ascii'))))
    assert len(records) == evidence['counts'][name]
    for row in records:
        for key in ['cash','net','paid','turnover','fees','opening','closing','drawdown','daily_min','daily_max']:
            if key in row:
                row[key] = float(row[key])
        for key in ['buys','sales','closures','months','loss_months','goal_months','full_payouts']:
            if key in row:
                row[key] = int(row[key])
    return records

def segment(items):
    worst = min(items, key=lambda m: m['net'])
    low = min(items, key=lambda m: m['closing'])
    total = math.fsum(m['net'] for m in items)
    paid = math.fsum(m['paid'] for m in items)
    assert abs(items[-1]['closing'] - items[0]['opening'] + paid - total) < 1e-6
    return dict(start=items[0]['month'], end=items[-1]['month'], net=money(total),
                monthly_mean_net=money(total / len(items)), payout=money(paid),
                ends=money(items[-1]['closing']), losses=sum(m['net'] < 0 for m in items),
                goal_months=sum(m['net'] >= 4000 for m in items), full_payouts=sum(m['paid']==4000 for m in items),
                worst_month=worst['month'], worst_net=money(worst['net']),
                lowest_close=money(low['closing']), lowest_month=low['month'])

def capital(key, cost='standard', mode='retain', n=126):
    sample = [r for r in accounts if (r['strategy'],r['cost'],r['mode'],r['months']) == (key,cost,mode,n)]
    if n==12:
        assert len(sample)==115
        return {r['start']: r for r in sample}
    assert len(sample)==1
    return sample[0]

def summarise(key):
    base = capital(key)
    pay = capital(key, mode='pay')
    annual = capital(key,n=12)
    checks = {k:capital(k,n=12) for k in ['spy','qqq','eight','named','first_pair']}
    paid = list(capital(key,mode='pay',n=12).values())
    strongest = max(annual.values(),key=lambda r:r['cash'])
    weakest = min(annual.values(),key=lambda r:r['cash'])
    months = {mode:[m for m in monthly if m['strategy']==key and m['cost']=='standard' and m['mode']==mode]
              for mode in ['retain','pay']}
    return dict(standard=money(base['cash']), lower=money(capital(key,'lower')['cash']),
                stress=money(capital(key,'stress')['cash']), fresh_early=money(capital(key,n=60)['cash']),
                fresh_later=money(capital(key,n=66)['cash']), drawdown_pct=round(100*base['drawdown'],3),
                full_exits=base['closures'], sales=base['sales'], buys=base['buys'], turnover=money(base['turnover']),
                fees=money(base['fees']), loss_months=base['loss_months'], goal_months=base['goal_months'],
                paid=money(pay['paid']), after_pay=money(pay['cash']), payment_fees=money(pay['fees']),
                full_payouts=pay['full_payouts'], best_fresh_paid=money(max(r['paid'] for r in paid)),
                max_fresh_full_payouts=max(r['full_payouts'] for r in paid), annual_losses=sum(
                    r['cash'] < 40000 for r in annual.values()), annual_hits=sum(
                    r['cash'] >= 88000 for r in annual.values()), best_start=strongest['start'],
                best_cash=money(strongest['cash']), worst_start=weakest['start'], worst_cash=money(weakest['cash']),
                median_cash=money(median(r['cash'] for r in annual.values())), annual_wins={
                    k:sum(r['cash']>ref[d]['cash'] for d,r in annual.items()) for k,ref in checks.items()},
                periods={mode:[segment(items[:12]),segment(items[12:])] for mode,items in months.items()})

if __name__ == '__main__':
    assert sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    evidence = json.loads(study.read(OUT / 'Evidence.json'))
    assert evidence['seal'] == study.sha(study.read(HERE / 'Seal.json'))
    assert study.check() == json.loads(study.read(HERE / 'Seal.json'))['files']
    accounts, monthly, decisions, removals, shifts, draws = [rows(k) for k in
        ('Accounts','Months','Signals','Diagnostics','Calendar','Draws')]
    for k in ['Tickets','ShiftDates']:
        rows(k)
    names = ['wide','eight','named','qqq','spy','wide_no_nvda','first_pair','cash']
    data = {key:summarise(key) for key in names}
    retained = capital('wide')['cash']
    by_year = [d for d in decisions if d['strategy']=='wide']
    year_rows = []
    all_starts = {key:capital(key,n=12) for key in names}
    for d in by_year:
        year = d['effective'][:4]
        entries = [m for m in monthly if m['strategy']=='wide' and m['cost']=='standard' and m['mode']=='retain'
                   and m['month'].startswith(year)]
        net = segment(entries)
        year_rows.append(dict(**d, months=len(entries), carried_gain=net['net'],
                              carried_end=net['ends'], **{key:money(starts[year+'-01']['cash'])
                              if year != '2026' else '' for key,starts in all_starts.items()}))
    annual_windows = []
    for month, path in all_starts['wide'].items():
        annual_windows.append(dict(start=month,end=path['end'],**{key:money(v[month]['cash'])
                               for key,v in all_starts.items()}))
    strongest = sorted(all_starts['wide'].values(),key=lambda r:-r['cash'])[:10]
    lottery = [r['cash'] for r in draws]
    shifted = [r['cash'] for r in shifts if r['strategy'].startswith('anniversary_')]
    common = {r['strategy']:r['cash'] for r in shifts if not r['strategy'].startswith('anniversary_')}
    costs = {}
    for cost in ['lower','standard','stress']:
        starts = list(capital('wide',cost,n=12).values())
        payouts = list(capital('wide',cost,mode='pay',n=12).values())
        costs[cost] = dict(wide_early=money(capital('wide',cost,n=60)['cash']),
                           wide_later=money(capital('wide',cost,n=66)['cash']),
                           wide_best_year=money(max(r['cash'] for r in starts)),
                           wide_retained_target_hits=sum(r['cash']>=88000 for r in starts),
                           wide_paid=money(capital('wide',cost,'pay')['paid']),
                           wide_after_pay=money(capital('wide',cost,'pay')['cash']),
                           wide_max_fresh_full_payouts=max(r['full_payouts'] for r in payouts))
    summary = dict(study='PIP-257', alternatives=data, costs=costs,
                   strongest_overlapping_starts=[r['start'] for r in strongest],
                   times_selected=Counter(s[field] for s in by_year for field in ['top','second']),
                   sensitivity={r['strategy']:money(r['cash'] - retained) for r in removals},
                   calendar=dict(min=money(min(shifted)),max=money(max(shifted)),median=money(median(shifted)),
                                 wins={key:sum(v>x for v in shifted) for key,x in common.items()}),
                   random=dict(draws=len(lottery), min=money(min(lottery)),max=money(max(lottery)),
                               mean=money(mean(lottery)),median=money(median(lottery)),
                               ties=sum(x==retained for x in lottery),beat_wide=sum(x>retained for x in lottery),
                               draws_involving_2016_cb=sum('CB' in r['y2016'].split('+') for r in draws)),
                   evidence_sha256=study.sha(study.read(OUT / 'Evidence.json')))
    digests = {k:study.save(OUT / (k+'.csv'),study.as_csv(v)) for k,v in
               [('Annual',year_rows),('Windows',annual_windows)]}
    digests['Summary'] = study.save(OUT / 'Summary.json', study.pack(summary))
    digests['summarize.py'] = study.sha(study.read(HERE / 'summarize.py'))
    print(study.save(OUT / 'Derived.json', study.pack(digests)))
