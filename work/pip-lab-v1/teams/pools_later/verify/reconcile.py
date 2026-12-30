"""Verify the sealed PIP-180 lead outputs against the previously sealed independent results."""
import sys, importlib.util
from collections import Counter
from fractions import Fraction as F
from itertools import combinations
from math import ceil
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from frozen import HERE, OLD, read, checked, save, sha, m, run
LEAD = HERE.parent
spec = importlib.util.spec_from_file_location('previous_schema',OLD/'compare.py')
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
same = prior.same


def enrollment(ours, lead, scope):
    lo,mid,face = ours['admission']
    def amount(row):
        return ceil(F(row['required_exact']))
    provisional = amount(face)-m.PRINCIPAL
    guard = face['stop_possible']
    stop = dict(reuse=guard['reuse'],target_165=guard['target'],target_170=guard['extended'],
                target_165_and_bridge=guard['both'],target_170_and_bridge=guard['extended_both'])
    same('admission',lead['admission'],dict(allowance=m.CAP,minimum_fits=lo['fit'],minimum_required=amount(lo),
             minimum_immediate_receipt=face['reverse'],principals=3*m.PRINCIPAL,profile_required=amount(mid),
             provisional=provisional,room=m.CAP-provisional,stop_possible=stop,ticket_fits=face['fit'],
             ticket_required=amount(face)))
    same('primary',[lead['unchanged_cash'],lead['qualified'],lead['admitted']],[m.BALANCE,False,0])
    c = ours['counts']
    counts = Counter()
    for metrics in c['quality']:
        counts.update(metrics)
    counts['usable']=counts.pop('valid')
    same('context',lead['context'],dict(all_five=c['eligible'],chosen=c['selected'],old_rank=c['prior_leader_rank'],
          eligible_events=scope['in_scope'],archive_events=ours['filters']['kept'],prior_event_tallies_matched=True,
          visible=c['preselection'],quality=dict(counts),checks_with_in_period_predecessor=scope['with_predecessor']))


def cohorts(item, outcomes):
    # Confirm the number of wins from independently saved subgroup counts and net changes.
    alternatives = {sum(v>0 for v in group) for group in combinations(outcomes,item['closed'])
                    if sum(group)==(item['known'] or 0)}
    assert len(alternatives)==1
    return dict(starts=item['starts'],closed=item['closed'],net=item['net'],wins=next(iter(alternatives)))


def reconcile(label, secondary, overlap):
    day = read(HERE/(label+'.json'))['data']
    ref = read(LEAD/(label+'.json'))
    time = read(HERE/('Window-'+label+'.json'))
    assert time['proof']==sha(HERE/'After.json') and time['source']==sha(HERE/'clock_check.py')
    assert ref['sample']==label and ref['seal']==sha(LEAD/'Seal.json')
    enrollment(day,ref,time['predecessors'])
    keys = lambda t:(t['setup'],t['cut'],t['coverage'],t['policy'])
    books = {keys(t):t for t in day['portfolios']}
    extras = {keys(t):t['checks'] for t in day['checks']}
    prices = {t['cut']:t['states'] for t in day['liquidation']}
    funding = {(t['setup'],t['cut']):t for t in day['funding']}
    gaps = {(t['setup'],t['cut'],t['coverage']):t for t in day['pairs']}
    seen = set()
    for case in ref['conditional']:
        cut, setup = case['haircut_bps'],case['setup']
        same('liquidation',case['lot_coverage'],prices[cut])
        for variant in case['cases']:
            key = (setup,cut,variant['cover'])
            diff = gaps[key]
            same('paired',variant['advantage'],dict(known_advantage=diff['observed'],matched=diff['priced'],
                 total_advantage=diff['difference'],without_best=diff['without_best']))
            for side in ('clock','separate'):
                k = key+(side,)
                assert k not in seen
                seen.add(k)
                same('ledger',variant[side]['ledger'],prior.portfolio(books[k],day['passive_per_ticket']))
                for event,more,leg,cash in zip(variant[side]['rows'],extras[k],books[k]['slots'],
                                               funding[setup,cut]['slots'],strict=True):
                    merged = dict(more,bridge=cash['bridge'],target=cash['target'])
                    position = prior.result_fields(leg,merged)
                    position['gaps']=more['gaps']
                    same('ranked_exit',event,position)
    assert seen==set(books)
    for tested in ref['dated']:
        fee = tested['rate']
        picked = funding[{5080:'october',2575:'new'}[fee],tested['haircut_bps']]
        attempts = []
        for rank in time['rank_order']:
            row = picked['slots'][rank-1]
            fits = row['status']=='purchased'
            attempts.append(dict(bought=fits,bridge_if_new=row['bridge_if_new'],bridge_needed=bool(row['bridge']),
                   entry='priced',estimate_fits=fits,rank=rank,reserve=row['reserve'],target=row['target'],
                   target_only_reserve=row['target_only']))
        same('dated',tested,dict(rate=fee,haircut_bps=picked['cut'],attempts=attempts,bought=picked['purchases'],
                                 hypothetical_fits=picked['purchases'],provisional_admitted=0))
    same('date_duplicate',secondary['dated'],[z for z in ref['dated'] if z['haircut_bps']==75])
    same('date_stress_duplicate',secondary['dated_stress'],[z for z in ref['dated'] if z['haircut_bps']==150])
    same('immediate_duplicate',secondary['immediate'],ref['immediate'])
    prices = {(r['rank'],r['cut']):r for r in day['reverse']}
    for item in ref['immediate']:
        i,cut = item['rank'],item['haircut_bps']
        src = prices.pop((i,cut))
        with_setup,free = [books[s,cut,'strict','separate']['slots'][i-1] for s in ('new','reuse')]
        fees = 2*(free['basis']-m.PRINCIPAL)
        expected = dict(rank=i,haircut_bps=cut,entry='priced',delayed_december=with_setup.get('after'),
                       delayed_reuse=free.get('after'),minimum=src['required'],rounded_screen=src['rounded'])
        for key,old in [('unchanged','unchanged'),('post_buy','post_purchase')]:
            q = src[old]
            value = q['net_after_network']
            expected[key] = dict(state='priced',receipt=value+fees,meets_floor=q['passed'],
                        meets_rounded=q['rounded_passed'],reuse_change=value-m.PRINCIPAL,
                        december_change=value-m.PRINCIPAL-with_setup['locked'])
        same('immediate',item,expected)
    assert not prices
    effect = {(r['setup'],r['cut'],r['policy']):r for r in overlap['impact'][label]}
    for group in secondary['cohorts']:
        setup,cut,side = group['setup'],group['cut'],group['rule']
        amount = effect.pop((setup,cut,side))
        outcomes = [r['after'] for r in books[setup,cut,'strict',side]['slots'] if 'after' in r]
        same('repeated',group['shared'],cohorts(amount['repeat'],outcomes))
        same('other',group['unique'],cohorts(amount['other'],outcomes))
    assert not effect


def main():
    checked()
    for name,h in read(HERE/'After.json')['sources'].items():
        assert sha(HERE/name)==h
    for name,h in read(LEAD/'Seal.json')['manifest']['files'].items():
        assert sha(LEAD/name)==h
    extra = read(LEAD/'Supplement.json')
    assert extra['seal']==sha(LEAD/'Seal.json')
    overlap = read(HERE/'Overlap.json')
    for label in ('opening','late'):
        assert sha(LEAD/(label+'.json'))==extra['inputs'][label]
        reconcile(label,extra['results'][label],overlap)
    for category in ('assets','pools'):
        stats = overlap['groups'][category]
        numbers = {frozenset((q['a'],q['b'])):q['common'] for q in stats['pairs']}
        original_matches = lambda a,b:numbers[frozenset((a+'_later',b+'_original'))]
        assert stats['earlier']==6
        matches = lambda a:sum(original_matches(a,b) for b in ['opening','late'])
        expected = dict(all_unique=stats['distinct'],common=stats['shared_later'],late_vs_same_prior=original_matches('late','late'),
                       new_only=stats['new'],opening_vs_same_prior=original_matches('opening','opening'),
                       prior_repeated_distinct=stats['overlap'],prior_repeated_starts=stats['repeated_starts'],
                       prior_unique=stats['earlier'],repeated_late=matches('late'),repeated_opening=matches('opening'),
                       unique=stats['later'])
        same('overlap',extra['results']['overlap'][category],expected)
    print(dict(prior.counts),dict(prior.errors))
    assert not prior.errors
    save('Comparison.json',dict(checks=dict(prior.counts),mismatches=dict(prior.errors),
             lead={f:sha(LEAD/f) for f in ('Seal.json','opening.json','late.json','Supplement.json')},
             independent={f:sha(HERE/f) for f in ('After.json','Window-late.json','Window-opening.json','reconcile.py')}))


if __name__=='__main__':
    run(main)
