"""Synthetic modifications stay in memory."""
from copy import deepcopy
from pathlib import Path
import runpy

C = runpy.run_path(str(Path(__file__).with_name('check.py')))
check, served, require = C['check'], C['served'], C['require']


def exercise(receipt, http):
    cycle = receipt['cycle']
    total = 0

    def reject(fn, reason):
        nonlocal total
        try:
            fn()
        except ValueError as exc:
            require(str(exc) == reason, 'unexpected rejection ' + str(exc))
            total += 1
        else:
            raise ValueError('accepted ' + reason)

    for patch, reason in ((dict(state='skipped'), 'no_pair_state'),
                          (dict(state='recent',quote_health=True), 'no_pair_state'),
                          (dict(quote_health=0), 'flags'), (dict(skipped=2.0), 'counts'),
                          (dict(projected=False), 'hold_count'), (dict(at=float('nan')), 'chronology')):
        reject(lambda: check(receipt | patch, cycle), reason)
    for patch, reason in ((dict(checked_at=http['checked_at']-1), 'served_window'),
                          (dict(checked_at=http['checked_at']+1), 'served_window'),
                          (dict(recent=True), 'served_freshness'),
                          (dict(state='safety_skipped'), 'served_no_pair'),
                          (dict(candidates=True), 'served_count')):
        reject(lambda: served(receipt, http | patch), reason)
    for patch, reason in ((dict(complete=False), 'served_monitor'), (dict(at=http['at']+1), 'served_publication'),
                          (dict(cycle=cycle+1), 'served_publication'), (dict(fresh_until=1), 'served_deadline')):
        reject(lambda: served(receipt, http | dict(monitor=http['monitor'] | patch)), reason)

    r = deepcopy(receipt)
    r.update(at=998, failed=0, state='recent', quote_health=True, label_totals={'complete':1,'safety':2})
    r['counts'].update(complete=1, now_ms=1000000)
    for delta, fresh, expected in ((1,1,'fresh_through_observation'), (0,1,'boundary'),
                                   (0,0,'boundary'), (-1,1,'boundary'), (-1,0,'boundary'),
                                   (-2,0,'expired_by_observation'), (-2002,0,'expired_before_publication')):
        r['counts']['fresh_until_ms'] = 1000000 + delta
        r['row_counts']['fresh_rows'] = fresh
        r.update(state='recent' if delta > -2002 else 'expired', quote_health=delta > -2002)
        out = check(r, cycle)
        require(out['timing'] == expected and bool(out['holds']) == (-2002 < delta <= 0), 'clock')
        total += 1
    reject(lambda: check(r | dict(state='recent',quote_health=True), cycle), 'false_fresh')
    r['counts']['fresh_until_ms'] = 1000500
    reject(lambda: check(r, cycle), 'early_expiry')
    r.update(state='recent', quote_health=True)
    reject(lambda: check(r, cycle), 'missing_fresh_match')
    r['row_counts']['fresh_rows'] = 1
    h = http | dict(checked_at=1000, before=999.99, after=1001.01, at=998, state='recent',
                    recent=True, monitor=http['monitor'] | dict(at=998, complete=1, failed=0))
    for end, state, held in ((999.99,'expired',False), (1000,'recent',True),
                             (1000.5,'recent',True), (1000.5,'expired',True),
                             (1001,'recent',False)):
        r['counts']['fresh_until_ms'] = int(end*1000)
        h['monitor']['fresh_until'] = end
        evidence = served(r, h | dict(state=state, recent=state=='recent'))
        require(evidence['upper_inclusive'] is False and evidence['lower'] == 1000
                and evidence['upper'] == 1001 and bool(evidence['holds']) == held, 'bucket')
        total += 1
    return total
