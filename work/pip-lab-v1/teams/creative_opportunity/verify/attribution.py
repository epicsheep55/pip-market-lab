"""Descriptive audit of the fixed PIP-172 choices, after independent scoring. No reselection."""
import csv
import json
from collections import Counter
from datetime import UTC, datetime
from replicate import HERE, as_json, frozen, sha


def read(name):
    contents = (HERE/name).read_bytes()
    assert sha(contents) == after['files'][name]['sha']
    return list(csv.DictReader(contents.decode('ascii').splitlines()))


def utc(x):
    return datetime.fromtimestamp(int(x),UTC).isoformat()


def inspect(group):
    chosen = [r for r in days if r['group'] == group and r['period'] == 'full' and r['reason'] == 'signal']
    closed = [r for r in trades if r['group'] == group and r['period'] == 'full' and r['cost']=='standard']
    events = {(r['decision'],r['side']): r for r in closed}
    assert len(closed) == 2*len(chosen) == len(events)
    rows, contributions, counts, outcomes = [], Counter(), Counter(), Counter()
    for call in chosen:
        when = call['decision']
        x, y = events[when,'laggard'], events[when,'peer']
        assert (x['symbol'],y['symbol']) == (call['laggard'],call['peer'])
        assert x['entry'] == y['entry']
        profit = int(x['net'])
        excess = profit - int(y['net'])
        contributions[x['symbol']] += profit
        counts[x['symbol']] += 1
        key = 'picked_daily_worst' if x['symbol']==call['worst'] else 'picked_other'
        outcomes[key+'_calls'] += 1
        outcomes[key+'_net'] += profit
        outcomes[key+'_over_peer'] += excess
        rows.append(dict(entered_utc=utc(x['entry']), laggard=x['symbol'], peer=y['symbol'],
                         laggard_exit=utc(x['exit']), peer_exit=utc(y['exit']),
                         laggard_net=profit, peer_net=int(y['net']), advantage=excess,
                         laggard_status=x['status'], peer_status=y['status']))
    return dict(net_by_name=contributions, sales_by_name=counts, daily_worst=outcomes,
                best_own=max(rows,key=lambda r:r['laggard_net']),
                best_gap=max(rows,key=lambda r:r['advantage']),
                worst_gap=min(rows,key=lambda r:r['advantage']))


if __name__ == '__main__':
    after = json.loads((HERE/'After.json').read_bytes())
    days, trades, holds = map(read,['midnights.csv','events.csv','passive.csv'])
    audit = {group:inspect(group) for group in ['majors','solana']}
    audit['unpriced_holds'] = [dict(group=r['group'],period=r['period'],symbol=r['symbol'],
                                  missing_utc=utc(r['missing'])) for r in holds
                                 if r['status']=='unresolved' and r['cost']=='standard']
    audit['files'] = {file:sha((HERE/file).read_bytes()) for file in ['After.json', 'attribution.py']}
    print(frozen('Attribution.json',as_json(audit)))
