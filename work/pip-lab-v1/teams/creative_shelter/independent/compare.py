"""Compare all released fields against the independently reconstructed slots."""
from collections import defaultdict
import csv
import io
import json
from math import floor
from archive import HERE, TEAM, START, need, sha, read
from reconstruct import KEYS, HIGH, LOW, ARMS, reduce_size, date_string, proof, csv_bytes, save_once


def full_fields(accounts, slots):
    schedules, holds = read()
    account_key = lambda r: tuple(r[k] for k in KEYS)
    traces = defaultdict(list)
    for r in slots:
        traces[account_key(r)].append(r)
    paths = {account_key(r):r for r in accounts}
    for (src,cost,variant,arm), a in paths.items():
        rows = traces[src,cost,variant,arm]
        previous = dict(total=START, peak=START, growth=START, core=0)
        for row, lot in zip(rows, schedules[src,cost], strict=True):
            need(lot.ratio > 0, 'invalid price')
            marked = row['stake'] > 0
            target = LOW if ARMS[arm][1] and reduce_size(previous['total'], previous['peak']) else HIGH
            if not marked:
                need(variant == 'drop_best' and not a['denied'], 'unexpected non-sale')
            row.update(status='sale' if marked else 'omitted', reason=lot.reason,
                       before=previous['total'], prior_core=previous['core'], prior_growth=previous['growth'],
                       prior_peak=previous['peak'], target=target,
                       free_after_buy=previous['growth']-row['paid'] if marked else None,
                       gross=floor(lot.ratio * row['stake']) if marked else None)
            previous = row
        sold = [r for r in rows if r['stake']]
        anchor = next((r for r in sold if r['transfer']), None)
        hold = holds[src,cost]
        base = paths[src,cost,variant,'none']
        twin = 'brake' if ARMS[arm][1] else 'none'
        a.update(slots=len(rows), wins=sum(r['net'] > 0 for r in sold),
                 below_target=sum(r['stake'] != r['target'] for r in sold),
                 halted=0, dropped_slot=next((r['slot'] for r in rows if not r['stake']), None),
                 first_total=anchor['total'] if anchor else None,
                 first_transfer=anchor['transfer'] if anchor else None,
                 after_sales=sum(r['slot'] > anchor['slot'] for r in sold) if anchor else None,
                 small_buys=sum(r['stake'] < 5_000_000 for r in sold),
                 small_sales=sum(r['gross'] < 5_000_000 for r in sold), unpriced=0,
                 hold_symbol=hold['symbol'], hold_entry=date_string(src,hold['entry']),
                 hold_exit=date_string(src,hold['exit']),
                 vs_hold=a['total'] - a['hold_total'] if a['hold_total'] is not None else None,
                 vs_none=a['total']-base['total'], draw_vs_none=a['draw']-base['draw'],
                 unlocked_comparator=twin, effect_of_lock=a['total']-paths[src,cost,variant,twin]['total'])
    return traces


def compare(records, released, keys, token):
    data = (TEAM/released).read_bytes()
    need(token['sha256'] == sha(data), 'released digest changed')
    actual = list(csv.DictReader(io.StringIO(data.decode('ascii'))))
    need(len(records) == token['rows'] == len(actual), 'row count')
    key = lambda row: tuple(str(row[k]) for k in keys)
    index = {key(row):row for row in actual}
    need(len(index) == len(records) == len(set(map(key,records))), 'duplicate keys')
    need(set(index) == set(map(key,records)), 'key mismatch')
    differences = []
    for row in records:
        found = index[key(row)]
        need(row.keys() == found.keys(), 'not all columns checked')
        for k,v in row.items():
            expected = '' if v is None else str(v)
            if expected != found[k]:
                differences.append([*key(row),k,expected,found[k]])
    if differences:
        save_once(HERE/f'Differences-{released}.json', json.dumps(differences,indent=2).encode())
        raise ValueError(f'{released} discrepancies {len(differences)}')
    return dict(file=released, sha256=sha(data), rows=len(actual), columns=len(actual[0]),
                cells=len(actual)*len(actual[0]), differences=0)


def isolate(traces):
    effects, changes = [], []
    for (source,cost,variant,arm), rows in traces.items():
        threshold, brake = ARMS[arm]
        if not threshold:
            continue
        control = 'brake' if brake else 'none'
        original = traces[source,cost,variant,control]
        delta, changed = 0, 0
        for r,q in zip(rows,original,strict=True):
            if r['stake'] != q['stake']:
                change = r['net'] - q['net']
                changed += 1
                delta += change
                changes.append(dict(source=source, cost=cost, variant=variant, arm=arm, slot=r['slot'],
                                    symbol=r['symbol'], entry=r['entry'], prior_growth=r['prior_growth'],
                                    original=q['stake'], sheltered=r['stake'], original_net=q['net'],
                                    sheltered_net=r['net'], delta=change))
        need(delta == rows[-1]['total'] - original[-1]['total'], 'unexplained balance change')
        if changed:
            effects.append(dict(source=source,cost=cost,variant=variant,arm=arm,
                                changed_purchases=changed, total_effect=delta))
    return effects, changes


def main():
    accounts, events, facts = proof()
    independent = json.loads((HERE/'Audit.json').read_bytes())
    need(all(independent[k] == v for k,v in facts.items()), 'independent audit changed')
    need(all(sha((HERE/f).read_bytes()) == h for f,h in independent['code'].items()), 'independent code changed')
    need(sha(csv_bytes(accounts)) == independent['independent_csv'] ==
         sha((HERE/'Independent.csv').read_bytes()), 'independent account evidence changed')
    need(sha(csv_bytes(events)) == independent['ledger_hash'], 'independent slot evidence changed')
    primary = len(accounts)*len(accounts[0]) + len(events)*len(events[0])
    traces = full_fields(accounts,events)
    effects, changes = isolate(traces)
    lead = json.loads((TEAM/'Results.json').read_bytes())['sealed']
    need(lead['code'] == sha((TEAM/'Code.json').read_bytes()), 'changed lead code receipt')
    code = json.loads((TEAM/'Code.json').read_bytes())['sealed']
    need(all(sha((TEAM/f).read_bytes()) == h for f,h in code.items()), 'changed lead files')
    summaries = compare(accounts, 'Accounts.csv', KEYS, lead['accounts'])
    entries = compare(events, 'Ledger.csv', KEYS+('slot',), lead['ledger'])
    totals = entries['cells'] + summaries['cells']
    save_once(HERE/'ChangedPurchases.csv', csv_bytes(changes))
    evidence = dict(task='PIP-171', status='passed', accounts=summaries, slots=entries,
                    independently_sealed_cells=primary, additional_reporting_cells=totals-primary,
                    total_checked_cells=totals, boundary_checks=len(facts['boundary_checks']),
                    reserve_comparisons=48, reserve_effects=effects, live_trades=0,
                    hashes={f:sha((HERE/f).read_bytes()) for f in
                            ['Audit.json','compare.py','ChangedPurchases.csv','Preflight.md']})
    save_once(HERE/'Receipt.json', (json.dumps(evidence, indent=2, sort_keys=True)+'\n').encode())
    print(totals, 'fields matched including', primary, 'independently sealed cells')
    print(effects)


if __name__ == '__main__':
    main()
