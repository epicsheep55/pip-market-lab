"""Check both local gate versions and reconcile the lead's calendar independently."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
OLD = '28a52ba303e43af44ad2701cfad27048b3b52b2d83ab301cd1010c38f9802f68'
NEW = '5af1625f8a9fd5a9cade81a2184b21bfeaa1c55840ee2ef842b556f5b9eebd29'


def require(ok, error):
    if not ok:
        raise ValueError(error)


def signature(path):
    return sha256(path.read_bytes()).hexdigest()


def guard(name, expected):
    path = TEAM/name
    require(signature(path) == expected, 'version changed')
    return runpy.run_path(str(path))


def calendar():
    path = TEAM/'Calendar.json'
    lead = json.loads(path.read_bytes())
    ours = json.loads((HERE/'Recount.json').read_bytes())
    require(lead['bucket_starts_and_exclusive_end'] == ['2026-'+s for s in ours['bucket_starts_and_exclusive_end']],
            'date cutoffs')
    require(lead['study_sha256'] == signature(TEAM/'calendar_study.py'), 'lead code changed')
    source = TEAM.parents[1]/'run01'
    receipt = json.loads((source/'receipt.json').read_bytes())
    require(signature(source/'receipt.json') == ours['receipt_sha256'], 'source mismatch')
    ledgers = {}
    for row in receipt['records']:
        file = source/('arm-%02d.json' % row['worker'])
        require(signature(file) == row['sha'], 'changed ledger')
        for group, book in json.loads(file.read_bytes())['books'].items():
            for o in book['outcomes']:
                if o['scenario'] == 'standard':
                    ledgers.setdefault((group, o['phase']), []).append(o)
    for group in ('majors', 'solana'):
        for k in ('closed_by_period', 'unresolved_by_period', 'earlier_decisions_sold_on_or_after_boundary',
                  'coverage'):
            require(ours[group][k] == lead[group][k], group+'/'+k)
        for a, b in zip(ours[group]['by_arm'], lead[group]['by_arm'], strict=True):
            require(a['arm'] == b['arm'] and a['closed_by_period'] == b['closed_by_period']
                    and bool(a['unresolved_decision_day']) == b['unresolved']
                    and a['later_net_micro_usd'] == b['original_full_net_micro_usd']
                    and a['stress_net_micro_usd'] == b['original_stress_micro_usd']
                    and a['later_SOL_control_micro_usd'] == b['original_passive_micro_usd'], 'book')
        purchase = {r[0] for o in ledgers[group, 'later'] for r in o['trades']}
        missing = {o['unresolved']['decision'] for o in ledgers[group, 'later'] if o['unresolved']}
        require(len(purchase) == lead[group]['distinct_closed_decision_times']
                and len(purchase | missing) == lead[group]['distinct_all_purchase_times'], 'decision seconds')
    # Difference arrays over inclusive SOL entry and exit hours. Multiple open books
    # still count as one clock at each hour in each basket.
    def exposure(group, phase):
        changes = Counter()
        for book in ledgers[group, phase]:
            for r in book['trades']:
                if r[1] in ('SOLUSDC', 'SOLUSDT'):
                    changes[r[2]//3600] += 1
                    changes[r[3]//3600 + 1] -= 1
        occupied = set()
        level = 0
        for h in range(min(changes), max(changes)+1):
            level += changes[h]
            if level:
                occupied.add(h)
        return occupied
    summary = {}
    for phase, days in [('validation', 120), ('later', 61)]:
        expected = dict(ours['broad_later_vs_solana'][phase])
        expected['six_hour_slots'] = days*4
        expected['shared_SOL_hourly_marks_during_closed_positions'] = len(
            exposure('majors', 'later') & exposure('solana', phase))
        require(expected == lead['broad_later_vs_solana'][phase], 'SOL clocks')
        summary[phase] = expected
    return {'source_sha256': signature(path), 'books_matched': 24, 'overlap': summary}


def fixture(gate, change=None, reseal=True):
    p, r, pin, v = gate['example']()
    if change:
        change(p, r, v)
    if reseal:
        pin = v['plan_hash'] = gate['digest'](p)
        v['results_hash'] = gate['digest'](r)
    return p, r, pin, v


def assessment(gate, args, expected):
    observed = gate['assess'](*args)
    require(observed['state'] == expected and observed['live_authority'] is False,
            (observed, expected))
    return observed['reasons'] or [observed['state']]


def summary(gate, first):
    cases = {}
    for name, variant in json.loads((HERE/'FirstCheck.json').read_bytes())['cases'].items():
        args = fixture(first, lambda p,r,v: r[0]['stress'].update(variant['synthetic_stress_mutation']))
        assessment(first, args, 'REVIEW_ONLY')
        cases[name] = assessment(gate, args, 'HOLD')
    cases['revised_clean'] = assessment(gate, fixture(gate), 'REVIEW_ONLY')
    tamper = {
        'rewritten_clock': lambda p,r,v: p.update(frozen_at=p['frozen_at']-1),
        'unreported_result_change': lambda p,r,v: r[0]['standard'].update(closed=101),
    }
    for name, mutate in tamper.items():
        cases[name] = assessment(gate, fixture(gate, mutate, False), 'HOLD')
    invalid = {
        'duplicate_source': lambda p,r,v: r[1].update(evidence=r[0]['evidence']),
        'author_as_reviewer': lambda p,r,v: v.update(reviewer=p['author']),
        'whitespace_alias': lambda p,r,v: v.update(reviewer=' '+p['author']),
        'not_reproduced': lambda p,r,v: v.update(independent_replay=1),
        'unpriced_after_100_sales': lambda p,r,v: r[0]['stress'].update(missing=1),
        'missing_fold': lambda p,r,v: r.pop(),
        'missing_control': lambda p,r,v: r[1]['standard'].pop('passive'),
        'same_prior_label_time': lambda p,r,v: p.update(last_label=p['frozen_at']),
        'premature_review': lambda p,r,v: v.update(as_of=p['windows'][1]['end']-1),
        'context_overlap': lambda p,r,v: p.update(frozen_at=p['windows'][0]['start']-604799),
        'same_market': lambda p,r,v: (p['windows'][1].update(market='alpha'),r[1]['window'].update(market='alpha')),
        'distinct_label_same_rule': lambda p,r,v: p.update(revision=p['unchanged']),
        'low_count': lambda p,r,v: r[1]['stress'].update(closed=99),
        'clock_impossible': lambda p,r,v: r[1]['stress'].update(closed=9999),
        'unprofitable_stress': lambda p,r,v: r[0]['stress'].update(net=-1),
        'passive_tie': lambda p,r,v: r[1]['standard'].update(net=r[1]['standard']['passive']),
        'rule_tie': lambda p,r,v: r[0]['stress'].update(unchanged=r[0]['stress']['net']),
        'single_winner': lambda p,r,v: r[0]['stress'].update(best=r[0]['stress']['net']),
        'mismatched_ticket': lambda p,r,v: r[0]['standard'].update(ticket_cap=420000),
        'impossible_rule': lambda p,r,v: r[1]['stress'].update(unchanged=-9000000),
        'impossible_passive': lambda p,r,v: r[0]['standard'].update(passive=-626201),
        'higher_passive_under_stress': lambda p,r,v: r[1]['stress'].update(passive=r[1]['standard']['passive']+1),
    }
    for name, mutate in invalid.items():
        cases[name] = assessment(gate, fixture(gate, mutate), 'HOLD')
    return cases


def interval_grid(gate):
    # Independent exact-rational model. A displayed integer g corresponds to the
    # range of price multiples [g/m, (g+1)/m), where m includes both charges.
    factors = [620000*Fraction(998, 1000)**2, 620000*Fraction(995, 1000)**2]
    tested, counts = set(), Counter()
    for ratio in [Fraction(1, 10**8), Fraction(1, 3), Fraction(21, 20)] + [Fraction(i, 50) for i in range(1, 61)]:
        g, h = (int(ratio*m) for m in factors)
        for offset in range(-4, 5):
            gross = g, h+offset
            if gross in tested:
                continue
            tested.add(gross)
            a, b = [x/f for x,f in zip(gross, factors)]
            c, d = [(x+1)/f for x,f in zip(gross, factors)]
            ok = min(gross) >= 0 and max(a,b) < min(c,d)
            args = fixture(gate, lambda p,r,v: (r[0]['standard'].update(passive=g-626200),
                                                 r[0]['stress'].update(passive=h+offset-632400)))
            assessment(gate, args, 'REVIEW_ONLY' if ok else 'HOLD')
            counts['consistent' if ok else 'held'] += 1
    return {'cases': len(tested), **counts, 'discrepancies': 0}


if __name__ == '__main__':
    require(sys.version_info[:2] == (3, 12), 'Python 3.12 required')
    old, new = guard('gate.py', OLD), guard('rev2/gate.py', NEW)
    report = {'scope': 'Independent retrospective counts plus synthetic gate challenges. No trading authority.',
              'first_gate_sha256': OLD, 'revised_gate_sha256': NEW, 'calendar': calendar(),
              'summary_cases': summary(new, old), 'passive_control_grid': interval_grid(new)}
    raw = (json.dumps(report, indent=2, sort_keys=True)+'\n').encode()
    path = HERE/'Challenge.json'
    if not path.exists():
        with path.open('xb') as out:
            out.write(raw)
    require(path.read_bytes() == raw, 'preserve first results')
    print(len(report['summary_cases']), 'summary tests and', report['passive_control_grid'])
