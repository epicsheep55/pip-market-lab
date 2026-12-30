"""Independent cross-check of local worker claims. No external project code."""
from datetime import UTC, datetime
from functools import cache
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
LAB = HERE.parents[2]
PIN = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
FILES = {}


def verify(test, message):
    if not test:
        raise ValueError(message)


def read(path, expected=None):
    raw = path.read_bytes()
    fingerprint = sha256(raw).hexdigest()
    if expected:
        verify(fingerprint == expected, 'digest mismatch ' + path.name)
    FILES[path.relative_to(LAB).as_posix()] = fingerprint
    return raw


def jsonfile(path, expected=None):
    return json.loads(read(path, expected))


def bounds(prior, known, unpriced):
    # Build a later order one item at a time. Known items cannot swap. Each added
    # item scores one for every remaining item it also outranks in the prior order.
    @cache
    def suffix(n, unresolved):
        tail = known[n:] + unresolved
        if not tail:
            return 0, 0, 1
        low, high, totals = [], [], []
        for head in known[n:n+1] + unresolved:
            points = sum(prior[head] > prior[i] for i in tail)
            a, b, count = suffix(n + int(head not in unresolved),
                                 tuple(i for i in unresolved if i != head))
            low.append(a + points)
            high.append(b + points)
            totals.append(count)
        return min(low), max(high), sum(totals)
    return suffix(0, unpriced)


def ranking(books, validation, name):
    original = jsonfile(TEAM/'control_basket'/'Results.json')[name]
    check = jsonfile(TEAM/'control_basket'/'Checks.json')[name]
    earlier = {i: b['net'] for i, b in validation.items()}
    newer = {i: b['net'] for i, b in books.items() if b['net'] is not None}
    verify(len(earlier) == 12 and None not in earlier.values() and
           len(set(earlier.values())) == 12 and len(set(newer.values())) == len(newer), 'rank ties')
    leader = max(earlier, key=earlier.get)
    missing = tuple(sorted(set(earlier)-set(newer)))
    known = tuple(sorted(newer, key=newer.get, reverse=True))
    rank = known.index(leader)+1
    preserved = sum(earlier[i] > earlier[j] for i, j in combinations(known, 2))
    lo, hi, count = bounds(earlier, known, missing)
    verify(original['selected_id'] == leader and original['later_rank_bounds'] ==
           [rank, rank + len(missing)] and original['pair_orders']['preserved'] == preserved, 'rank')
    verify([lo, hi] == check['possible_preserved_strict_order_range']
           and count == check['strict_rank_completions'], 'rank bounds')
    return dict(leader=leader, later_rank=[rank, rank+len(missing)], preserved=preserved,
                known_pairs=len(known)*(len(known)-1)//2, strict_completions=count,
                possible_preserved=[lo, hi])


def comparison(sets, include_children=True):
    focus = sets[11]
    counts = {'matched': sum(k in sets[1] or k in sets[9] for k in focus), 'count': len(focus)}
    if include_children:
        counts.update(also_momentum=len(focus & sets[1]), also_reversion=len(focus & sets[9]),
                      also_both=len(focus & sets[1] & sets[9]))
    return counts


def signals(key, protocol):
    pins = protocol['sources'][key]
    info = jsonfile(LAB/'inputs'/f'{key}.json', pins['json'])
    lines = read(LAB/'inputs'/f'{key}.jsonl', pins['jsonl']).splitlines()
    slots = {}
    for line in lines:
        hour, _, states = json.loads(line)
        observations = [(symbol, x) for symbol, x in zip(info['symbols'], states, strict=True)
                        if x is not None]
        picks = {}
        if len(observations) >= 4:
            # Test the claim by treating signal 11 as a selector of 1 and 9.
            winner = min(((-x[2], symbol) for symbol, x in observations if x[2] > 0 and x[1] > 0),
                         default=None)
            loser = min(((x[11], symbol) for symbol, x in observations
                         if x[11] <= -1.75 and x[9] < 0.4), default=None)
            positive = sum(x[2] > 0 for _, x in observations)
            if winner:
                picks[1] = winner[1]
                if 5*positive >= 3*len(observations):
                    picks[11] = winner[1]
            if loser:
                picks[9] = loser[1]
                if 5*positive <= 2*len(observations) and loser[0] < -1.75:
                    picks[11] = loser[1]
        slots[info['start'] + 3600*hour] = picks
    return slots


def intersect(sample, books, by_time):
    opens, paths, full = {}, {}, {}
    first = int(datetime.strptime(sample['from_utc'], '%Y-%m').replace(tzinfo=UTC).timestamp())
    times = range(first, first+sample['six_hour_rows']*21600, 21600)
    shortest = min(books[k]['audit']['reviews'] for k in (1, 9, 11))
    for k in (1, 9, 11):
        b = books[k]
        full[k] = {(t, by_time[t][k]) for t in times if k in by_time[t]}
        opens[k] = {(r[0], r[1]) for r in b['trades']}
        paths[k] = {tuple(r[:6])+tuple(r[7:8]) for r in b['trades']}
        u = b['unresolved']
        if u:
            opens[k].add((u['decision'], u['asset']))
        verify(opens[k] <= full[k], 'recorded opening not reconstructed')
        verify(sum(k in by_time[t] for t in times[:b['audit']['reviews']])
               == b['audit']['signals'], 'pre-halt count')
    for name, ours in [('adaptive_opens', comparison(opens)),
                       ('adaptive_sale_paths', comparison(paths, False)),
                       ('adaptive_choices', comparison(full))]:
        verify(all(sample[name][field] == count for field, count in ours.items()), name)
    return dict(full_calendar=comparison(full), openings=comparison(opens),
                sale_paths=comparison(paths, False),
                adaptive_signals_through_shortest_review_history=sum(11 in by_time[t] for t in times[:shortest]))


def chronology(books):
    source = jsonfile(TEAM/'change_guard'/'Checks.json')['archival_negative_control']
    stamps = sorted([r[0] for b in books for r in b['trades']] +
                    [b['unresolved']['decision'] for b in books if b['unresolved']])
    claim = source['all']
    verify(len(stamps) == claim['decisions'] and len(set(stamps)) == claim['distinct_seconds']
           and max(stamps) < datetime.fromisoformat(source['hypothetical_freeze_utc']).timestamp(),
           'historical coverage')
    code = TEAM/'change_guard'/'guard.py'
    read(code, 'de5db390a176eaa04ab4abe7dd1e03d21907891bba07a432a558c3a79bc3975a')
    guard = runpy.run_path(str(code))
    digest, inspect = guard['digest'], guard['inspect_revision']
    controls = {}
    for case in ('losses', 'reuse', 'stale_seal', 'prior_outcome_tie', 'same_reviewer',
                 'missing_sale', 'decision_at_prior_exit'):
        old = [dict(run='prior', rule=digest('x'), known_through=999, status='failed', events=['prior_1'])]
        plan = dict(run='test', rule=digest('y'), replaces=digest(old), change='new rule', author='andy',
                    frozen=999 if case == 'prior_outcome_tie' else 1000, windows=[[2000, 4000], [5000, 7000]])
        reg = dict(plan=digest(plan), reviewer='andy' if case == 'same_reviewer' else 'bess',
                   recorded=7100, rows=[dict(event=f'id_{t}', inputs_known=t-2, decision=t,
                                             settled=t+9, net_micro_usd=-1)
                                       for start in (2000, 5000) for t in range(start, start+2000, 20)])
        if case == 'reuse':
            reg['rows'][-1]['event'] = 'prior_1'
        if case == 'missing_sale':
            reg['rows'][-1]['settled'] = None
        if case == 'decision_at_prior_exit':
            reg['rows'][5]['settled'] = reg['rows'][6]['decision']
        pins = dict(history=digest(old), plan=digest(plan), register=digest(reg))
        if case == 'stale_seal':
            reg['rows'][11]['net_micro_usd'] = 100
        result = inspect(old, plan, reg, pins)
        verify(result['state'] == ('chronology_only' if case == 'losses' else 'hold')
               and result['promotion'] is False, case)
        controls[case] = result
    return dict(archived=len(stamps), distinct_seconds=len(set(stamps)),
                newest_utc=datetime.fromtimestamp(max(stamps), UTC).isoformat(), synthetic=controls)


def main():
    verify(sys.version_info[:2] == (3, 12), 'Python 3.12 required')
    archive = jsonfile(LAB/'run01'/'receipt.json', PIN)
    procedure = jsonfile(LAB/'protocol.json', archive['plan'])['data']
    arms = {}
    for r in archive['records']:
        i = r['worker']
        arms[i] = jsonfile(LAB/'run01'/f'arm-{i:02d}.json', r['sha'])['books']
    strata = jsonfile(TEAM/'vote_overlap'/'Checks.json')['strata']
    report = dict(scope='Peer validation on original ledgers, no new test of profitability.',
                  rankings={}, overlaps={}, files=FILES)
    later = []
    for group in ('majors', 'solana'):
        by_time = signals(group, procedure)
        selection = {}
        for phase in ('explore', 'validation', 'later'):
            books = {i: next(o for o in row[group]['outcomes'] if o['scenario'] == 'standard'
                             and o['phase'] == phase) for i, row in arms.items()}
            sample, = [s for s in strata if s['basket'] == group and s['phase'] == phase]
            report['overlaps'][group + '/' + phase] = intersect(sample, books, by_time)
            selection[phase] = books
        later.extend(selection['later'].values())
        report['rankings'][group] = ranking(selection['later'], selection['validation'], group)
    report['revision'] = chronology(later)
    raw = (json.dumps(report, indent=2, sort_keys=True)+'\n').encode()
    target = HERE/'Peers.json'
    if not target.exists():
        with target.open('xb') as stream:
            stream.write(raw)
    verify(raw == target.read_bytes(), 'retain original peer results')
    print(json.dumps(report['rankings']))
    print(json.dumps({key: value for key, value in report['overlaps'].items() if key.endswith('later')}))


if __name__ == '__main__':
    main()
