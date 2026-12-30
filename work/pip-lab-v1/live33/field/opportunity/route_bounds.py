"""What the aggregate labels can show about observed route failures."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import combinations,product
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
PIN = '3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f'


def overlap(n,*margins):
    assert all(type(k) is int and 0<=k<=n for k in margins)
    # With no row linkage, permute the marginal flags in every possible way.
    values = {len(set.intersection(*map(set,group))) for group in product(
        *(tuple(combinations(range(n),k)) for k in margins))}
    lo,hi = max(0,sum(margins)-(len(margins)-1)*n),min(margins)
    assert values == set(range(lo,hi+1))
    return lo,hi


def build():
    load = runpy.run_path(str(HERE/'limits.py'))['read']
    packet = (HERE.parent/'dataset/Receipt.json').read_bytes()
    assert sha256(packet).hexdigest() == PIN
    summary = json.loads(packet)
    assert summary['aggregate_complete'] and not summary['discrepancies']
    assert summary['sequence']['first_count'] == 1 and summary['cycles']==list(range(17738,17750))
    sizes,checks,reports,labels = [],[],[],Counter()
    bounds = {k:[0,0] for k in ('migration_yes','guard_yes','both_yes')}
    for cycle in summary['cycles']:
        name = f'screens/{cycle}.json'
        screen,digest = load(name)
        assert digest == summary['files'][name]
        n = screen['counts']['candidates']
        q = screen['counts']['requested']
        m = screen['row_counts']
        assert m['matched'] == m['reference'] == n
        assert screen['failed'] == q == screen['label_totals'].get('entry_split_refused',0)
        assert screen['counts']['complete']==0
        if q:
            assert screen['counts']['reports']==n
        sizes.append(n)
        checks.append(q)
        reports.append(screen['counts']['reports'])
        labels.update(screen['label_totals'])
        g,t = m['RUG_GUARD'],m['MIGRATION']
        for k,columns in [('migration_yes',(t,)),('guard_yes',(g,)),('both_yes',(g,t))]:
            l,u = overlap(n,q,*columns)
            bounds[k][0] += l
            bounds[k][1] += u
    assert sum(sizes)==summary['totals']['candidates']==31
    assert sum(checks)==summary['totals']['failed']==9
    assert sum(reports)==summary['totals']['reports']==30
    assert bounds==dict(migration_yes=[6,9],guard_yes=[2,9],both_yes=[2,9])
    assert labels==Counter(safety=21,recency=1,entry_split_refused=9)
    mix = runpy.run_path(str(HERE/'mixture.py'))
    mix['verify']()
    result = mix['compare'](sum(sizes),sum(reports),sum(checks),0)
    assert result['simultaneous_match'] is False and result['implied_check_and_pair_rate']=='15/31'
    return dict(shared_receipt_sha256=PIN, unchanged_observed_labels=dict(labels),
                cycles_with_checks=sum(bool(x) for x in checks),
                failed_review_exposure=str(Fraction(sum(checks),sum(sizes))),
                failed_review_overlap_outer_bounds=bounds,
                checked_with_report=sum(checks), two_example_mixture=result,
                extra_pairs_demonstrated=0, hypothetical_more_pairs_fixed_checks=[0,sum(checks)],
                route_eligibility_unknown=True, foregone_return=None)


if __name__=='__main__':
    print(build())
