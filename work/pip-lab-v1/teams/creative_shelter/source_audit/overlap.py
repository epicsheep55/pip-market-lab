"""Post-audit diagnostic only. Repeated fee schedules and coincident positions."""
import json
import sys
from collections import defaultdict
from audit import BTC, H, HERE, check, digest, lines

check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
check(digest(HERE/'Receipt.json')=='fa221b074299d196c9c0592a7508955e73a9f2f391fac091ff41f7e6e506c12d',
      'source receipt changed')
by_cost = {k:defaultdict(list) for k in ('standard','stress')}
for row in lines(H/'trades.csv'):
    if (row['window']=='full' and row['rule']=='renew' and row['omitted'] in ('','ZECUSDT')
            and row['scenario'] in by_cost):
        key = row['group'] + ('_no_ZEC' if row['omitted'] else '')
        by_cost[row['scenario']][key].append((row['symbol'],row['entry'],row['exit']))
for row in lines(BTC/'common_clock/Trades.csv'):
    if row['rule'] == 'sma':
        by_cost[row['case']]['BTC'].append(('BTCUSDT',row['entry_date'],row['exit_date']))
a, b = by_cost.values()
check(a == b, 'fee cases changed the intervals')
check(all(len(v)==len(set(v)) for v in a.values()),'duplicate within one path')
hourly = [lot for name, lots in a.items() if name!='BTC' for lot in lots]
pairs, trimmed = (set(a[name]) for name in ('majors','majors_no_ZEC'))
report = dict(kind='Exploratory overlap audit only', checker=digest(HERE/'overlap.py'),
              receipt=digest(HERE/'Receipt.json'), fee_schedule_identical=True,
              all_active_rows=2*(len(hourly)+len(a['BTC'])), daily_slots_per_cost=len(a['BTC']),
              hourly_slots_per_cost=len(hourly), hourly_distinct_intervals=len(set(hourly)),
              hourly_distinct_entries=len({r[:2] for r in hourly}),
              shared_broad_entries=len({r[:2] for r in pairs} & {r[:2] for r in trimmed}),
              shared_broad_intervals=len(pairs & trimmed))
blob = (json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
target = HERE/'Overlap.json'
if not target.exists():
    with target.open('xb') as f:
        f.write(blob)
check(target.read_bytes()==blob,'overlap diagnostic changed')
print(blob.decode())
