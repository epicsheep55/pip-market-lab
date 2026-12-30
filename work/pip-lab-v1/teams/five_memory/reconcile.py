"""Cross-check against two independent challenges, then write a compact table."""
from pathlib import Path
from fractions import Fraction
import csv
import io
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay as r
import score

PINS = {
    'Coverage.json': score.COVERAGE,
    'Scores.json': 'cbf48a9b5c9a563bc1b4f08ed5127f2de4eab9c6b5bc9241870be645ef3c769e',
    'Perturbation.json': 'f65336b815a96c829079a188d4c47b1e563a367cb5534de33856adfae0dd508b',
    'arithmetic/Check.json': '9ee7e3d0c8fb5d4d831162130f9cf780f38bce9ae5f48154519ee37187e769f6',
    'arithmetic/Challenge.json': 'dee402a4ba7f66b82b2c95e5ea53c21afb51595395a69decb1144b5a9f21809a',
    'falsify/Archive.json': 'ca7019de7dad328405bb3bd4402adf416818ed5e637c3bc51737bebb95658c2f',
    'falsify/Challenge.json': 'ead503d16718a0c134eefe622b65e53f8fa163a8632d1fb9dd263b43e83e18a7',
}


def export(paths, source):
    f = io.StringIO()
    out = csv.writer(f, lineterminator='\n')
    out.writerow(['basket','period','rule','name','comparable','baseline_closes','filtered_closes',
                  'baseline_prefix_net','filtered_prefix_net','sol_net','filtered_minus_best_positive',
                  'filtered_minus_highest_sale','equal_count_net_expectation','activity_effect',
                  'selection_effect','stress_original_status','stress_original_prefix_net','stress_filtered_status',
                  'stress_filtered_prefix_net','canceled_opens','unknown_exits','skipped','cold','unavailable',
                  'fully_qualified'])
    for key,v in sorted(paths.items(),key=lambda item:(item[0][:-3].split('/')[0],item[0].endswith('later'),item[0])):
        g,i,stage = key.split('/')
        a = source[key]['audit']
        gates = source[key]['gates']
        ratio = lambda k: '' if v[k] is None else f'{float(Fraction(*v[k])):.4f}'
        out.writerow([g,stage,i,v['label'],v['valid'],v['base']['n'],v['memory']['n'],
                      v['base']['net'],v['memory']['net'],v['sol'],v['without_win'],v['without_highest_sale'],
                      ratio('equal_count'),ratio('activity_effect'),ratio('selection_effect'),
                      v['stress_base']['status'],v['stress_base']['net'],
                      v['stress_memory']['status'],v['stress_memory']['net'],a['no_entry'],a['unpriced'],
                      gates.get('skip',0),gates.get('cold',0),gates.get('unavailable',0),v['pass_window']])
    path = HERE/'Comparison.csv'
    b = f.getvalue().encode()
    if not path.exists():
        with path.open('xb') as fh:
            fh.write(b)
    r.need(path.read_bytes()==b)
    return r.h(path)


def main():
    result = {k:json.loads(r.pinned(HERE/k,v)) for k,v in PINS.items()}
    schedule = score.inputs()
    scores = result['Scores.json']
    r.need(scores['scoring'] == r.h(HERE/'score.py'))
    scored = scores['paths']
    alt = result['arithmetic/Check.json']['paths']
    r.need(set(schedule)==set(alt) and len(alt)==72)
    r.need(set(scored)=={k for k in schedule if not k.endswith('explore')})
    n, decisions, tested = 0, 0, 0
    for k, other in alt.items():
        dates = [[e['decision'], e['gate']] for e in schedule[k]['events']]
        r.need(dates == other['decisions'], k+' timing discrepancy')
        decisions += len(dates)
        if k not in scored:
            continue
        v = scored[k]
        r.need(v['decisions'] == dates)
        tested += len(dates)
        for mode in ('memory','base','stress_base','stress_memory'):
            for field in ('n','net','wins','status'):
                r.need(v[mode][field] == other[mode][field], k+' '+mode+' '+field)
                n += 1
        for item in ('sol','without_win','equal_count'):
            r.need(v[item] == other[item], k+' '+item)
            n += 1
        if v['valid']:
            adj = Fraction(*v['selection_effect'])
            r.need(adj+Fraction(*v['activity_effect']) == v['memory']['net']-v['base']['net'])
            r.need(v['memory']['net']-Fraction(*v['equal_count']) == adj)
    primary = result['Perturbation.json']
    r.need(primary['method']==r.h(HERE/'mutate.py'))
    trials = primary['totals']
    r.need(trials['changed']==0 and trials['new_returns']==trials['trials']==2*decisions)
    r.need(trials['broken_disagrees']>0)
    controls = result['arithmetic/Challenge.json']
    r.need(controls['altered_current_outcomes']==controls['matching_choices']==decisions)
    audit = result['falsify/Archive.json']
    r.need(audit['compared_events']==decisions and not audit['discrepancy_count'])
    scratch = result['falsify/Challenge.json']
    r.need(scratch['agreement'] and not scratch['discrepancy_count'])
    hits = [x for arr in audit['canceled_following_slots'].values() for x in arr if x['changed']]
    joint = [k for k in scored if k.endswith('/later') and scored[k]['pass_window'] and
             scored[k.replace('/later','/validation')]['pass_window']]
    r.need(not joint and not scores['joint'] and scores['dates_are_fresh'] is False)
    report = dict(plan=r.PLAN,receipt=r.RECEIPT,inputs=PINS,method=r.h(Path(__file__)),
                  comparison_csv=export(scored,schedule),matched_numbers_and_statuses=n,matched_decisions=decisions,
                  evaluated_decisions=tested,matched_portfolio_windows=len(scored),
                  changed_actions_if_canceled_openings_removed=len(hits),
                  net_of_affected_sales=sum(x['recorded_net_micro_usd'] for x in hits),
                  independent_mutation_trials=controls['matching_choices'],direct_mutations=trials,
                  discrepancies=0,joint=joint,verdict='historical_rejection')
    r.save('Match.json',report)


if __name__ == '__main__':
    main()
