"""PIP-466 evidence. Reuse the historical projection and exercise count accounting.

Fictitious counts never substitute for the scanner or a two-leg receipt.
"""
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
audit_module = runpy.run_path(str(HERE / 'funnel.py'))
audit, fields, forwarded = (audit_module[k] for k in ('audit', 'FIELDS', 'PASSED'))


def fixture(n, stop, *, complete=True, **outcomes):
    """Declare every synthetic stage through stop. Split the measured incoming count."""
    prior = n
    rows = {}
    for stage, labels in fields.items():
        counts = dict.fromkeys(labels, 0)
        counts.update(outcomes.get(stage, {}))
        assert forwarded[stage] not in outcomes.get(stage, {})
        counts[forwarded[stage]] = prior - sum(counts.values())
        rows[stage] = counts
        prior = counts[forwarded[stage]]
        if stage == stop:
            break
    assert set(outcomes) <= rows.keys() and stop in rows
    return audit(n, rows, complete=complete)


def example():
    local = dict(safety_or_migration_false=1, no_recent_sale=1, chart_deferred=1)
    choices = {
        'missing_scan': audit(None, {}, complete=False),
        'observed_empty': fixture(0, 'discovery'),
        'known_pool_ineligible': fixture(1, 'lookup', lookup=dict(confirmed_ineligible_pool=1)),
        'pool_identity_unknown': fixture(1, 'lookup', lookup=dict(identity_unverified=1)),
        'expired_during_inspection': fixture(1, 'inspection', inspection=dict(expired_after_inspection=1)),
        'complete_local_checks': fixture(3, 'route', route=local),
        'same_labels_missing_evidence': fixture(3, 'route', complete=False, route=local),
        'missing_client': fixture(1, 'route', route=dict(no_client_or_nonlive=1)),
        'reader_only': fixture(1, 'route'),
        'reader_exception': fixture(1, 'route', route=dict(indicative_route_unavailable=1)),
        'dispatch_unattributed': fixture(1, 'dispatch', dispatch=dict(unattributed=1)),
        'pair_unattributed': fixture(1, 'outcome', outcome=dict(unattributed=1)),
        'quota_after_handoff': fixture(1, 'dispatch', dispatch=dict(quota_or_cooldown=1)),
        'unknown_after_send': fixture(1, 'dispatch'),
        'no_pair': fixture(13, 'outcome',
            discovery=dict(held_or_reserved=1, waiting_or_overflow=1),
            lookup=dict(confirmed_ineligible_pool=1, warming_only=1),
            pool=dict(incompatible_excluded=1),
            selection=dict(repeat_deferred=1, outside_final_shortlist=4),
            route=dict(safety_or_migration_false=1),
            dispatch=dict(quota_or_cooldown=1),
            outcome=dict(exit_refused=1)),
        'summary_only': fixture(1, 'outcome'),
    }
    demand_none = {k for k,v in choices.items() if v['demand'] == 'none'}
    assert demand_none == {'observed_empty','known_pool_ineligible','complete_local_checks'}
    for name in ('same_labels_missing_evidence','expired_during_inspection','missing_scan',
                 'pool_identity_unknown','missing_client'):
        assert choices[name]['demand'] == 'unknown'
    for name, state in {'reader_only':'dispatch_unknown', 'quota_after_handoff':'skipped_locally',
                        'unknown_after_send':'outcome_unknown','no_pair':'no_usable_summary',
                        'summary_only':'summary_present'}.items():
        assert choices[name]['demand'] == 'required' and choices[name]['observation'] == state
    assert choices['no_pair']['reader_handoffs'] == 2
    assert choices['no_pair']['candidates_with_entry_attempt'] == 1
    assert choices['summary_only']['two_way_summaries'] == 1
    assert choices['reader_exception']['reader_handoffs'] is None
    assert choices['dispatch_unattributed']['candidates_with_entry_attempt'] is None
    assert choices['pair_unattributed']['two_way_summaries'] is None
    assert all(v['provider_health'] == 'unassessed' and not v['trade_authority'] and
               v['fresh_sales'] == 0 for v in choices.values())
    return choices


def prior():
    source = LAB / 'progress50' / 'steps' / 'amounts' / 'Agreement.json'
    data = json.loads(source.read_text(encoding='utf-8'))
    assert data['agree'] is True
    out = {}
    for group in ('all','exact50'):
        block = data['study'][group]
        assert sum(block['reasons'].values()) == block['rows']
        assert sum(block['preliminary_reasons'].values()) == block['preliminary']
        assert block['preliminary'] + block['reasons']['safety'] + block['reasons']['no_sale'] == block['rows']
        assert block['quote'] == block['preliminary_usable'] == block['reasons'].get('verified', 0)
        assert block['approved'] == 0
        out[group] = {k:block[k] for k in
                      ('rows','markets','preliminary','preliminary_usable','approved','reasons')}
    assert out['exact50']['rows'] == 88 and out['exact50']['preliminary'] == 20
    assert out['exact50']['preliminary_usable'] == 0 and out['all']['preliminary_usable'] == 1
    return dict(source=source.relative_to(LAB).as_posix(), sha256=sha256(source.read_bytes()).hexdigest(),
                scope='PIP-414 historical reviews. exact50 is a subset of all. No discovery or dispatch denominator.',
                discovery_count=None, candidates_with_entry_attempt=None, reader_handoffs=None,
                current_provider_health='unassessed', **out)


def build():
    return dict(task='PIP-466', offline=True, trade_authority=False, fresh_sales=0,
                archive=prior(), synthetic=example(),
                convention='Synthetic batches count one opportunity per unique mint. Terminal outcomes are exclusive. Unknown downstream values are null.')


if __name__ == '__main__':
    print(json.dumps(build(), indent=2, sort_keys=True))
