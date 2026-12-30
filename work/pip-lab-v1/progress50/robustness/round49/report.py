"""Reconcile all owner modules and prepare the sealed PIP-396 tables in memory."""
import csv
import importlib
import io
import json
from ledger import CASH, CELLS, D, MONTHS, STARTS, TESTS, archive, edge, slices

OWNERS = ('critic','breadth','horizons','median_day','extension','drawdown','omit_jump','peer_drop','concentration')
GROUPS = {**{k:(k,) for k in TESTS}, 'sale_and_coin':('less_sale','less_coin'), 'all':TESTS}
DOLLARS = {'net':'cash','less_sale':'no_best','less_coin':'no_asset','less_month':'no_month'}


def value(x):
    return format(x,'f') if isinstance(x,D) else x


def table(rows):
    dest = io.StringIO(newline='')
    writer = csv.DictWriter(dest, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k:value(v) for k,v in row.items()})
    return dest.getvalue().encode('utf-8')


def reconcile(cases):
    reports = {n:importlib.import_module(n+'.module').analyze(cases) for n in OWNERS}
    for name, result in reports.items():
        assert set(result) == {'|'.join(cell) for cell in CELLS}
        if name != 'breadth':
            assert all(set(d) == set(STARTS) for d in result.values())
    rows = []
    for (feed,micro), lots in cases.items():
        cell = feed+'|'+micro
        prev_n, prev_net = 0,D()
        for i,(start,a,b) in enumerate(slices(lots)):
            audit = {k:r[cell][start] for k,r in reports.items() if k != 'breadth'}
            cash, adj, hours, days = [audit[k] for k in ('median_day','drawdown','horizons','extension')]
            for k, outcome in (('all',a),('clean',b)):
                count,*money = audit['critic'][k]
                assert outcome['n'] == count
                assert list(map(D,money)) == [outcome[field] for field in TESTS], (cell,start,k)
            for obj, scores in ((audit['concentration'],a),(audit['omit_jump'],a),
                                (audit['peer_drop'],b),(cash,a)):
                for key in obj.keys() & scores.keys():
                    check = D(obj[key]) if isinstance(scores[key],D) else obj[key]
                    assert check == scores[key], (cell,start,key,check,scores[key])
            assert adj['in_n'] + adj['overlap_n'] == a['n']
            assert adj['out_n'] + adj['overlap_n'] == prev_n
            assert prev_net + D(adj['in_net']) - D(adj['out_net']) == a['net']
            prev_n,prev_net = a['n'],a['net']
            assert cash['n'] == a['n'] and D(cash['net']) == a['net']
            assert D(cash['cash_change']) == a['net'] + D(cash['debit_in']) - D(cash['debit_out'])
            assert hours['carry_in'] == audit['peer_drop']['removed_n'] == a['n']-b['n']
            assert D(audit['peer_drop']['removed_net']) == a['net']-b['net']
            assert hours['carry_out'] == int(D(cash['debit_out'])>0)
            assert hours['carry_in'] == int(D(cash['debit_in'])>0)
            assert hours['no_buy_days'] == days['unfunded_days'] and not days['unreviewed_days']
            assert hours['vacant_days'] <= hours['no_buy_days'] <= days['days']
            assert days['reviews'] == days['days']*4
            if start == STARTS[-1]:
                receipt = reports['breadth'][cell]
                assert receipt['n'] == receipt['decision_matches'] == receipt['exact'] == a['n']
                assert receipt['review_matches'] == days['reviews']
                assert not hours['carry_in'] and not hours['carry_out']
                assert all(a[t]+CASH == D(receipt['published'][k]) for t,k in DOLLARS.items())
            rows.append(dict(feed=feed,micro=micro,start=start,last=MONTHS[i+3],
                **a, **{v:a[k]+CASH for k,v in DOLLARS.items()},
                clean_n=b['n'],**{'clean_'+k:b[k] for k in TESTS},
                removed_net=a['net']-b['net'],**hours,
                **{k:days[k] for k in ('days','unreviewed_days','blank_days','nominated_unfunded_days')},
                **{k:cash[k] for k in ('debit_in','debit_out','cash_change')}, **adj))
    return rows


def starts_table(rows):
    entries = []
    for i,s in enumerate(STARTS):
        group = [r for r in rows if r['start']==s]
        assert {(r['feed'],r['micro']) for r in group} == set(CELLS) and len(group)==4
        entries.append(dict(start=s,last=MONTHS[i+3],days=group[0]['days'],
            **{p+test:sum(all(r[p+k]>0 for k in keys) for r in group)
               for p in ('','clean_') for test,keys in GROUPS.items()}))
    return entries


def clusters(entries,key):
    spans = []
    for i, row in enumerate(entries):
        if row[key] == 4:
            if i and entries[i-1][key] == 4:
                spans[-1][1] = row['start']
            else:
                spans.append([row['start'],row['start']])
    return spans


def evaluate():
    cases = archive()
    rows = reconcile(cases)
    summary = starts_table(rows)
    metrics, final = {}, {}
    unanimous = {r['start'] for r in summary if r['net']==4}
    for feed, micro in CELLS:
        group = [r for r in rows if (r['feed'],r['micro']) == (feed,micro)]
        last = group[-1]
        final[feed+'|'+micro] = dict(
            earlier_unanimous_above=sum(r['start'] in unanimous and r['net']>last['net'] for r in group[:-1]),
            earlier_above=sum(r['net']>last['net'] for r in group[:-1]),
            earlier_less_vacant=sum(r['vacant_days']<last['vacant_days'] for r in group[:-1]),
            final_minus_previous=value(last['net']-group[-2]['net']))
        metrics[feed+'|'+micro] = {
            k:{'pass':sum(r[k]>0 for r in group),
               **{label:[a['start'],value(a[k]+CASH)] for label, a in
                 ((label,fn(group,key=lambda r:r[k])) for label,fn in [('min',min),('max',max)])}}
            for k in TESTS}
    totals = {p+k:{'positive_cells':sum(r[p+k] for r in summary),
                   'unanimous':sum(r[p+k]==4 for r in summary),
                   'start_clusters':clusters(summary,p+k)} for p in ('','clean_') for k in GROUPS}
    last = [r for r in rows if r['start']==STARTS[-1]]
    assert sum(r['n'] for r in last) == 96
    counted = [r for r in rows if r['start']!=STARTS[0]]
    original = [r for lots in cases.values() for r in lots if r['exit']>=edge(12)]
    checks = dict(study='PIP-396', source='PIP-388', new_prices=0, new_accounts=0,
        full_sale_rows=sum(map(len,cases.values())), restart_repeats=len(original),
        restart_entry_times=len({r['entry'] for r in original}),
        restart_entries_by_coin=len({(r['entry'],r['symbol']) for r in original}),
        later_window_sale_rows=sum(r['n'] for r in counted),
        reused_from_previous_window=sum(r['overlap_n'] for r in counted),
        carry_in_cells=sum(r['carry_in'] for r in rows),carry_out_cells=sum(r['carry_out'] for r in rows),
        changed_values=sum(r[k]!=r['clean_'+k] for r in rows for k in TESTS),
        changed_sign_verdicts=sum((r[k]>0)!=(r['clean_'+k]>0) for r in rows for k in TESTS),
        vacant_day_changes_without_stop_bar=sum(r['vacant_days']!=r['vacant_ex_stop'] for r in rows),
        tests=totals,cash_extremes_by_start=metrics,final_comparison=final)
    return {'Windows.csv':table(rows), 'Starts.csv':table(summary),
            'Checks.json':(json.dumps(checks,indent=2)+'\n').encode()}

