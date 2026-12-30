"""Derive the twenty expected Creative selector states, with exact units and day indices."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import csv,io,json,sys

HERE=Path(__file__).resolve().parent
assert __debug__
reference=json.loads((HERE/'Reference.json').read_bytes())
series=defaultdict(list)
for x in csv.DictReader((HERE/'Points.csv').read_text().splitlines()):
    series[x['window'],x['cost'],x['mode']].append(x)
assert len(series)==24
def usd(n):
    return f'{Decimal(n)/1_000_000:.6f}'

def claims(w,f,m):
    r=reference['periods'][w][f]['views'][m]
    path=series[w,f,m]
    assert all(date.fromisoformat(p['date_utc'])==date.fromisoformat(r['first_day'])+timedelta(days=i)
               for i,p in enumerate(path))
    assert len(path)==r['days'] and path[-1]['date_utc']==r['last_day']
    assert all(p['hold_three']==q['equity'] and p['cash_control']=='8000000'
               for p,q in zip(path,series[w,f,'Hold'],strict=True))
    assert all(int(path[-1][k])==r['final'] for k in ('equity','settled','free'))
    assert r['final']==8_000_000+r['net']==8_000_000+r['gross']-r['fees']
    assert r['fees']==r['fixed']+r['other_cost']
    assert r['without_best']==r['net']-max(0,r['best']['net'])
    assert r['sales']==sum(r['exit_type'].values())
    return dict(window=w,cost=f,mode=m,balance_usd=usd(r['final']),sales=r['sales'],wins=r['wins'],
                gross_wins=r['gross_wins'],gain_before_costs_usd=usd(r['gross']),costs_usd=usd(r['fees']),
                fixed_usd=usd(r['fixed']),variable_and_rounding_usd=usd(r['other_cost']),net_usd=usd(r['net']),
                declines=r['rejected'],declined_mondays=r['distinct_declined_dates'],
                without_best_net_usd=usd(r['without_best']),without_best_balance_usd=usd(8_000_000+r['without_best']),
                drawdown_pct=r['drawdown_pct'],days=len(path),first_utc=r['first_day'],last_utc=r['last_day'],
                first_close_usd=usd(int(path[0]['equity'])),second_close_usd=usd(int(path[1]['equity'])),
                last_index=len(path)-1,hold_final_usd=usd(int(path[-1]['hold_three'])))

def build():
    labels=[claims(w,f,m) for w in ['early','later'] for f in ['standard','stress']
            for m in ['Keep','Replace','Reset','Hold','BTC']]
    assert len(labels)==20 and sum(v['days'] for v in labels)==25_260
    s=io.StringIO(newline='')
    writer=csv.DictWriter(s,fieldnames=labels[0].keys(),lineterminator='\n')
    writer.writeheader()
    writer.writerows(labels)
    output=HERE/'Selector.csv'
    if '--write' in sys.argv and not output.exists():
        with output.open('xb') as f:f.write(s.getvalue().encode())
    assert output.read_bytes()==s.getvalue().encode()
    print('20 selector states, 25,260 dates, 25,260 corresponding three-holding marks and cash levels.')

if __name__=='__main__':
    build()
