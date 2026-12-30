"""Reconcile the sealed earlier-slice replay, preserving the two exception orders."""
import json
import sys
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from replica import HERE,LAB,ORIG,TRIAL,check,seal,sha
from replay_check import compare


def load(path):
    return json.loads(path.read_bytes())


def gather():
    pins = {'seal.json':'15c3ec347c46791d9a86ed00906869783112fe3dad3c3ba33cf535d085577eff',
            'reconstruction.json':'b886386b982285fdf7c17d9f579c3687a3d530f4c2e828c9b90634834c498f80',
            'diagnostic.json':'85e59a164d81e9593343d0a02f15558314c1031cab5e2dc5e178bc087eabc557'}
    check(seal()==pins['seal.json'],'original pin')
    for k,v in pins.items():
        check(sha(HERE/k)==v,k)
    d = load(HERE/'reconstruction.json')['details']
    diagnosis = load(HERE/'diagnostic.json')['details']
    check(d['seal']==diagnosis['seal']==pins['seal.json'],'independent design')
    check(diagnosis['original']==pins['reconstruction.json'] and
          diagnosis['script']==sha(HERE/'diagnose.py'),'discrepancy receipt')
    for table,expected in d['tables'].items():
        check(sha(HERE/(table+'.csv'))==expected,table)
    report = TRIAL/'Replay-2.json'
    check(sha(report)=='db622475f436c4e77f9b894ac374541ba134d0ae2a4a73ec4a611f5fda7af864','operator output')
    revised = load(TRIAL/'Design-2.json')
    first = load(TRIAL/'Design.json')
    failure = load(TRIAL/'Failure.json')
    check(revised['audit']==sha(TRIAL/'Failure.json'),'failure')
    check(revised['original']==failure['original']==sha(TRIAL/'Design.json'),'original')
    for name,expected in (revised['correction']|first['method']).items():
        check(sha(TRIAL/name)==expected,'operator method '+name)
    check(first['source']==sha(TRIAL/'Input.json') and first['prior_plan']==sha(TRIAL/'Plan.md')
          and first['prior']==sha(LAB/'pump_trial/Design.json')
          and first['price_source']==load(ORIG/'marks_check.json')['details']['archive'],'operator sources')
    source = load(LAB/'pump_trial/Design.json')
    for name,expected in source['sources'].items():
        check(sha(LAB/'pump_trial'/name)==expected,'prior method '+name)
    c = d['coverage']
    events = dict(curve_failed=c['curve_failed'],curve_landed=c['curve_landed'],
                  pumpswap_failed=c['pumpswap_failed'],pumpswap_landed=c['pumpswap_landed'],
                  d_earlier=c['prior_details'],d_later=c['later_details'],d_projected=c['read_d'],
                  o_earlier=c['before'],o_later=c['after'],o_projected=c['read_o'],
                  failed=c['curve_failed']+c['pumpswap_failed'],landed=c['matches'],observed=c['attempts'])
    filters = dict(curve=c['curve_landed'],failure=events['failed'],kept=d['migration_events'],
                   other_pool=c['pumpswap_landed']-d['migration_events'])
    check(sum(filters.values())==events['observed'],'attempts')
    prices = [Fraction(d['marks'][name]['price'])*1000000 for name in ('buy','sell')]
    check(all(x.denominator==1 for x in prices),'mark precision')
    prices = list(map(int,prices))
    verify = deepcopy(d['summary'])
    original = diagnosis['original_labels']
    alternate = diagnosis['formula_first_labels']
    compare(original,verify['all_labels'])
    delta = {k:alternate[k]-v for k,v in original.items() if alternate[k]!=v}
    n = diagnosis['fees_match_gross_diff']
    compare({'formula':n,'multi':-n},delta)
    compare({'multi to formula':n},diagnosis['label_differences'])
    compare(dict(observed_outside=n,entry_current=0,entry_prior=0,sale_current=0,sale_prior=0),
            diagnosis['timing_and_use'])
    compare([dict(flagged_by_frozen='multi',instruction='multi_hop_swap',matched_fees=True,
                  provisional_minus_G=0,recorded_minus_G=1,residue=0,route=True,rows=n)],diagnosis['exceptions'])
    compare(events,failure['events'])
    compare(dict(kept=d['migration_events'],**alternate),failure['labels'])
    compare(dict(gross_minus_one=n,gross_only=n,gross_only_residue=0,gross_only_routed=n,gross_plus_one=0),
            failure['exceptions'])
    # Only the reason breakdown switches precedence for this comparison. Keep the source untouched.
    verify['all_labels']=alternate
    op = load(report)
    scenarios = d['scenarios']
    check(len(scenarios)==18,'configurations')
    leader = sum(compare(a['single'],b['single']) for a,b in zip(scenarios,op['results']['scenarios'],strict=True))
    coverage = sum(compare(a['coverage'],b['coverage']) for a,b in zip(scenarios,op['results']['scenarios'],strict=True))
    expected = dict(seal=sha(TRIAL/'Design-2.json'),results=dict(events=events,filters=filters,
                    prices=prices,summary=verify,scenarios=scenarios))
    all_fields = compare(expected,op)
    groups = {k:compare(v,op['results'][k]) for k,v in expected['results'].items()}
    check(groups['scenarios']==leader+coverage+3*len(scenarios),'configuration names')
    check(sum(groups.values())+1==all_fields,'all fields')
    rejected = []
    for field in [('summary','lead','slots'),('scenarios',0,'single','quantity'),
                  ('scenarios',3,'single','zero_spendable'),('scenarios',12,'coverage','outcomes','unpriced'),
                  ('scenarios',17,'coverage','spendable','total'),('summary','all_labels','multi')]:
        changed = deepcopy(op)
        target = changed['results']
        for sub in field[:-1]:
            target=target[sub]
        target[field[-1]]+=1
        try:
            compare(expected,changed)
        except ValueError:
            rejected.append('.'.join(map(str,field)))
    check(len(rejected)==6,'comparison sensitivity')
    return dict(independent=pins,operator=dict(replay=sha(report),design=op['seal'],failure=revised['audit']),
                method=sha(HERE/'comparison.py'),matched_after_label_precedence=all_fields,
                matched_without_precedence_change=all_fields-len(delta),groups=groups,leader_fields=leader,
                coverage_fields=coverage,scenarios=len(scenarios),distinct_choices=verify['choices'],
                unchanged_selection_and_outcomes=True,overlap_rows=n,route_first=original,formula_first=alternate,
                formula_first_minus_route_first=delta,references=diagnosis['timing_and_use'],
                rejected_mutations=rejected)


if __name__=='__main__':
    checkfile = HERE/'comparison.json'
    evidence = gather()
    content = (json.dumps(evidence,sort_keys=True,indent=2)+'\n').encode('ascii')
    if not checkfile.exists():
        with checkfile.open('xb') as stream:
            stream.write(content)
    check(checkfile.read_bytes()==content,'comparison receipt')
    print(sha(checkfile))
