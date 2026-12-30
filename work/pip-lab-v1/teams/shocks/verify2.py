"""Read-only cross-check with the independent reader plus post-score arithmetic."""
from pathlib import Path
from datetime import datetime, UTC
from collections import defaultdict, Counter
import sys
import json
import csv
import io
from math import floor
sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import checked_inputs, load, HERE, require, raw, json_bytes, digest, emit, csv_bytes, H, timestamp

PRIMARY = 'e4aadb690997ccbc76c503e33b1a18acc11691a5c017af7f34ab39fcc168d846'
SEPARATE = '747cd52952b80922c4d615568122edc57ff9729efdb41f179b9593b7ced3c31b'


def checked_outputs(file, hash_value):
    doc = json.loads(raw(file, hash_value))
    return {name: raw(file.parent/name, h, 50_000_000) for name, h in doc['outputs'].items()}


def same(a, b, msg):
    require(json_bytes(a, True) == json_bytes(b, True), msg)


def group(data):
    out = defaultdict(list)
    for row in csv.DictReader(io.StringIO(data.decode('utf-8'))):
        tag = '|'.join(row[x] for x in ('window', 'cost', 'rule'))
        out[tag].append(row)
    return out


def verify(repeat):
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    own = checked_outputs(HERE/'Receipt2.json', PRIMARY)
    replica = checked_outputs(HERE/'independent'/'Receipt.json', SEPARATE)
    core, independent = (json.loads(k['Core.json']) for k in (own, replica))
    same(core, independent, 'different reconciled values or types')
    d, other = (json.loads(k['Diagnostics.json']) for k in (own, replica))
    sales, months = group(own['Sales.csv']), group(own['Monthly.csv'])
    require(core.keys() == d.keys() == other.keys() == months.keys(), 'account inventory')
    agreed = Counter()
    prices, _ = load(*checked_inputs())
    after = []
    for k, row in core.items():
        lead, check = d[k], other[k]
        def match(a, b, name):
            same(a, b, 'Disagreement in ' + k + ', ' + name)
            agreed[name] += 1
        for a, b in (('wins','wins'),('debits','debits'),('credits','credits'),('stops','stops'),
                     ('position_hours','asset_hours'),('peak_open','simultaneous'),
                     ('distinct_entry_hours','distinct_starts'),('fixed','fees_fixed'),
                     ('proportional','fees_proportional')):
            match(lead[a], check[b], a)
        match(lead['marked_fall']['maximum'], check['marked_draw'], 'hourly_drawdown')
        match(lead['delayed_hurdle_failed'], len(check['delayed_hurdle_failures']), 'delayed_room')
        match(lead['paired']['n'], check['matched'], 'matched')
        match(lead['paired']['net_gap'], check['matched_difference'], 'matched_net')
        match(lead['paired']['distinct_decisions'], check['matched_starts'], 'matched_decisions')
        match(lead['paired']['distinct_peer_trades'], check['unique_peers'], 'unique_peers')
        match({s[:-4]: r['net'] for s,r in lead['by_name'].items()}, check['by_name'], 'coins')
        for cut, info in lead['omissions'].items():
            match(dict(net=info['remaining_net'], sales=info['remaining_sales'], funded=info['funded']),
                  check['without'][cut], 'omit_'+cut)
        for m in months[k]:
            values = dict(credits=int(m['credits']), debits=int(m['debits']), free=int(m['closing_free']),
                          carry=int(m['open_cost']), mark=int(m['marked_end']), net_balance=int(m['closing_settled']),
                          open_count=int(m['open_lots']))
            match(values, check['monthly'][m['month']], 'monthly_cash')
        trades = sales[k]
        require(len(trades) == len(row['sales']), 'ledger length')
        for s, ref in zip(trades, row['sales'], strict=True):
            decision, name, buy, end, reason, change = ref
            match([s['decision'], s['symbol'], s['entry'], s['sale'], s['reason'], int(s['net'])],
                  [timestamp(decision), name, timestamp(buy), timestamp(end), reason, change], 'ledger')
            require(int(s['credit'])-int(s['debit']) == change ==
                    int(s['gross'])-int(s['fixed'])-int(s['proportional']), 'ledger arithmetic')
        if not k.endswith('|recovery'):
            continue
        # Fixed schedules only. This arithmetic does not create alternative orders.
        late = [s for s in trades if int(s['delayed_room']) <= 0]
        match(sum(int(s['net']) for s in late), check['delayed_hurdle_failures_net'], 'late_net')
        recovered = []
        for s in trades:
            entry, old, ratio = map(float, (s['entry_price'], s['before'], s['ratio']))
            def time_of(k):
                return int(datetime.fromisoformat(s[k]).timestamp())
            series = prices[s['symbol']]
            reference = series[time_of('decision')-27*H][3]
            sale_open = series[time_of('sale')][0]
            sale_price = sale_open if s['phase']=='open' else .85*entry
            require(old == reference and entry == series[time_of('entry')][0], 'stored prices')
            require(abs(sale_price/entry-ratio)<1e-12, 'stored sale ratio')
            if sale_price >= reference:
                recovered.append(s)
        by_start = Counter()
        for s in trades:
            if s['peer_net']:
                by_start[s['decision']] += int(s['net']) - int(s['peer_net'])
        by_start_net = sum(by_start.values())
        match(by_start_net - max([0, *by_start.values()]),
              check['paired_excluding_largest_positive_start'], 'paired_without_best_start')
        margin = lead['gross']-lead['proportional']
        n = len(trades)
        first_denial = next((timestamp(t) for t, names, statuses in row['decisions']
                            if 'budget' in statuses), None)
        after.append(dict(window=k.split('|')[0], cost=k.split('|')[1], sales=n,
                          last_sale=trades[-1]['sale'] if trades else None, first_budget_refusal=first_denial,
                          delayed_hurdle_failed=len(late), net_on_failed_delayed_room=sum(int(s['net']) for s in late),
                          at_or_above_reference_on_exit=len(recovered),
                          net_on_restored_reference=sum(int(s['net']) for s in recovered),
                          proportional_only_net=margin, fixed_only_net=lead['gross']-lead['fixed'],
                          max_whole_micro_fixed_per_side_for_positive_net=(margin-1)//(2*n)
                          if margin>0 and n else None, pairs=lead['paired']['n'],
                          matched_decisions=len(by_start), match_net=by_start_net,
                          match_net_without_top_decision=check['paired_excluding_largest_positive_start'],
                          disjoint_history_to_sale=check['disjoint_pairs_from_history']))
    after_hash = emit('After.csv', csv_bytes(after), repeat)
    summary = dict(primary_receipt=PRIMARY, separate_receipt=SEPARATE,
                   core_canonical_sha256=digest(json_bytes(core, True)),
                   checked_scenarios=len(core),
                   overlapping_rows={label: sum(len(v[label]) for v in core.values())
                                     for label in ['decisions','months','peers','sales']},
                   checks=dict(agreed), differences=0, post_score_table=after_hash,
                   old_fixed_size_comparisons=sum(v['matched_fixed_size'] for v in
                                                  json.loads(own['Comparison.json']).values()))
    print('Cross-check', emit('Match.json', json_bytes(summary), repeat), summary['overlapping_rows'])


if __name__ == '__main__':
    require(sys.argv[1:] in ([], ['write']), 'verify2.py [write]')
    verify(sys.argv[1:] == [])
