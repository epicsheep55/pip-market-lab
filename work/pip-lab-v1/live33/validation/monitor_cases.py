"""PIP-467 consumer expectations, independent of the staged reader implementation."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
BASE = runpy.run_path(str(HERE/'matrix.py'))
NOW, scan, status = (BASE[k] for k in ('NOW','scan','status'))


def fixture(rows, skipped, failed, complete, expires, *, at=NOW-1, cycle=8, **options):
    mon = dict(cycle=cycle, at=at, skipped=skipped, requested=failed+complete, failed=failed,
               complete=complete, fresh_until=NOW+expires if complete else 0)
    return status(rows, at=at, cycle=cycle, quote_monitor=mon, **options)


def cases():
    # Expected flags: recent market batch, 12-worker health, recent complete quote.
    skip = scan()
    reject = scan(False, 'entry no public Jupiter quote (HTTP 400)')
    deferred = scan(False, 'Quote deferred · required Sniper chart check failed')
    timeout = scan(False, 'exit quote timed out')
    good = scan(True)
    legacy = {'Jupiter':'2/5 USD marks · two-way quote'}
    yield 'no_candidates', fixture([],0,0,0,0,feed_outages=1), '000'
    yield 'no_check_needed', fixture([skip,deferred],2,0,0,0), '110'
    yield 'local_invalid_amount', fixture([scan(False,'invalid screening amount')],0,1,0,0), '110'
    yield 'rejected', fixture([reject],0,1,0,0), '110'
    yield 'second_leg_timeout', fixture([timeout],0,1,0,0), '110'
    yield 'checked_with_no_price_mark', fixture([good],0,0,1,49,sources={'Jupiter':'0/5 USD marks'}), '111'
    yield 'reference_quote', fixture([good],0,0,1,49), '111'
    yield 'veto_despite_coverage', fixture([scan(True,vetoes=['risk'],approved=False)],0,0,1,49), '111'
    yield 'risk_outage_no_quote', fixture([skip],1,0,0,0,risk_outage=True), '000'
    yield 'risk_outage_with_coverage', fixture([good],0,0,1,49,risk_outage=True), '001'
    yield 'fault_streak_with_coverage', fixture([good],0,0,1,49,fault_streak=1), '001'
    yield 'expired_at_report', fixture([scan(True,at=NOW-10)],0,0,1,-5,at=NOW-9), '110'
    yield 'expired_before_publication', fixture([scan(True,at=NOW-10)],0,0,1,-5), '110'
    yield 'age_sixty', fixture([good],0,0,1,0), '111'
    yield 'age_sixty_and_fraction', fixture([good],0,0,1,-.125), '110'
    yield 'new_failure_does_not_refresh', fixture([scan(True,at=NOW-10),timeout],0,1,1,-5), '110'
    yield 'mixed_verified_timeout_skipped', fixture([good,timeout,skip],1,1,1,48), '111'
    yield 'second_valid_pair_still_fresh', fixture([scan(True,at=NOW-10),good],0,0,2,50), '111'
    yield 'last_completed_while_next_running', fixture([good],0,0,1,40,
                                                       phase='scanning',reserved_cycle=9), '111'
    yield 'last_expired_while_next_running', fixture([good],0,0,1,-1,
                                                     phase='scanning',reserved_cycle=9), '110'
    yield 'legacy_label_cannot_replace_rejection', fixture([reject],0,1,0,0,sources=legacy), '110'
    yield 'legacy_label_cannot_replace_skip', fixture([skip],1,0,0,0,sources=legacy), '110'
    yield 'expired_leg_despite_label', fixture([good],0,0,1,-1,sources=legacy), '110'
    yield 'old_status', fixture([scan(True,at=NOW-140)],0,0,1,-90,at=NOW-136), '000'
    yield 'wrong_run', fixture([good],0,0,1,40,run_id='inactive'), '000'
    yield 'paper', fixture([good],0,0,1,40,paper=True), '000'
    replaced = fixture([good],0,0,1,40)
    replaced['workers']['role0']['pid'] = 501
    yield 'replacement_without_ballot', replaced, '101'
    for name, mut in [('mismatched_cycle', {'cycle':7}), ('mismatched_publication', {'at':NOW-1.25}),
                      ('invalid_expiry_far_ahead',{'fresh_until':NOW+120}),
                      ('invalid_complete_count',{'complete':True}), ('invalid_count_sum',{'failed':1})]:
        changed = fixture([good],0,0,1,40)
        changed['quote_monitor'].update(mut)
        yield name, changed, '110'


def evaluate(env):
    results = []
    for name, sample, expected in cases():
        output = BASE['report'](env,sample)
        keys = ('recent_market_batch','healthy','jupiter_recent_quotes')
        observed = ''.join(str(int(output[k])) if type(output.get(k)) is bool else '?' for k in keys)
        results.append(dict(case=name,expected=expected,observed=observed))
    return results


def verify_baseline():
    rows = evaluate(BASE['reader']())
    BASE['check'](len(rows)==len(set(r['case'] for r in rows))==32,'fixture count')
    exceptions = [r['case'] for r in rows if r['observed'] != r['expected']]
    return exceptions


if __name__ == '__main__':
    print('Pre-change reader lacks monitor support:', verify_baseline())
