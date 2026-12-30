"""Reconcile witnessed membership against the separate strict comparison.
No new screens. Both inputs are anonymous aggregates from one synthetic scan.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
TEAM = HERE.parents[1]


def require(ok, field):
    if not ok:
        raise ValueError('PIP-466 observed membership mismatch: ' + field)


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    saved = (HERE / 'Counts.json').read_bytes()
    strict = json.loads(saved)
    module = TEAM / 'funnel.py'
    require(strict['funnel_sha256'] == sha256(module.read_bytes()).hexdigest(), 'shared audit')
    audit = runpy.run_path(str(module))['audit']
    prior = strict['observed_prefix']
    require(strict['synthetic'] and strict['omitted_optional_sources'] == 1 and
            strict['entire_population'] is None and prior['inputs_complete'] is False,
            'missing optional source')
    require(prior == audit(prior['considered'], prior['stages'], complete=False), 'strict prefix')
    require(list(prior['stages']) == ['discovery', 'lookup'], 'contiguous prefix')

    # check.py verifies one changed watch was absent from the forwarded set
    # and one unconfirmed ordinary snapshot was present. Count the latter
    # as forwarded while retaining its independent identity flag separately.
    rows = deepcopy(prior['stages'])
    lookup = rows['lookup']
    observed = strict['synthetic_rows_forwarded']
    comparable = strict['verified_forwarded']
    require(comparable == lookup['priced'] == 3 and observed == 4, 'membership')
    unconfirmed = observed - comparable
    require(unconfirmed == 1 and lookup['identity_unverified'] == 2, 'independent identity')
    lookup['identity_unverified'] -= unconfirmed
    lookup['priced'] = observed
    current = audit(prior['considered'], rows, complete=False)
    require(current['stages']['discovery'] == prior['stages']['discovery'], 'denominator')
    require(current['stages']['lookup'] == dict(missing_price=1, identity_unverified=1,
            confirmed_ineligible_pool=0, warming_only=0, priced=4, unattributed=0), 'physical prefix')
    require(current['stages']['lookup']['priced'] == comparable + unconfirmed, 'side count')
    for prefix in (prior, current):
        require(prefix['demand'] == prefix['observation'] == 'unknown', 'unknown demand')
        require(all(prefix[name] is None for name in
                    ('reader_handoffs', 'candidates_with_entry_attempt', 'two_way_summaries')),
                'unobserved later stages')
        require(prefix['trade_authority'] is False and prefix['fresh_sales'] == 0, 'research only')
    return dict(synthetic=True, interpretation='priced means forwarded by discovery only',
                optional_sources_unobserved=strict['omitted_optional_sources'], entire_population=None,
                forwarded=observed, forwarded_external_identity_unconfirmed=unconfirmed,
                independently_comparable=comparable, changed_watch_not_forwarded=1,
                observed_membership=current, strict_counts_sha256=sha256(saved).hexdigest())


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


def verify():
    strict = runpy.run_path(str(HERE / 'check.py'))
    require(strict['serialized']() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'strict comparison')
    require(serialized() == (HERE / 'Observed.json').read_text(encoding='utf-8'), 'observed comparison')


if __name__ == '__main__':
    verify()
    print('PIP-466 verified four witnessed forwardings and three comparable rows, no downstream claims.')
