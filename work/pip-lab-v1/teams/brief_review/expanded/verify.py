"""Offline crosscheck of released columns only. Python 3.12 -B."""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PREFIX = 'teams/brief_review/expanded/'
hashes = {}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def strict(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), 'duplicate column')
    return data


def load(name):
    path = LAB / name
    require(path.resolve() == path and path.is_relative_to(LAB), 'unexpected file')
    body = path.read_bytes()
    hashes[name] = sha256(body).hexdigest()
    if name.endswith('.json'):
        return json.loads(body, object_pairs_hook=strict)
    return body


def digest(name):
    if name not in hashes:
        load(name)
    return hashes[name]


def eq(actual, expected, reason):
    def canonical(value):
        return json.dumps(value, allow_nan=False, sort_keys=True)
    require(canonical(actual) == canonical(expected), reason)


def at(time):
    return int(datetime.fromisoformat('2026-12-28T' + time).replace(tzinfo=UTC).timestamp())


def row(v, start, end):
    keys = 'all_10 approval_mints approval_pools approvals end history mandatory reverse_below reviews risk start tens unique_pools usable'.split()
    eq(sorted(v), sorted(keys + ['linked', 'approval_size_micro']), 'row columns')
    require(all(type(v[k]) is int and v[k] >= 0 for k in keys), 'row integer')
    eq([v['start'], v['end']], [at(start), at(end)], 'clock')
    eq(sorted(v['linked']), ['all', 'first', 'repeat'], 'linked groups')
    for data in (v['approval_size_micro'], *v['linked'].values()):
        require(all(type(z) is int and z >= 0 for z in data.values()), 'count integer')
    for data in v['linked'].values():
        eq(sorted(data), ['absent', 'ambiguous', 'old', 'sol', 'unresolved'], 'categories')
    n = v['approvals']
    eq(sum(v['approval_size_micro'].values()), n, 'size denominator')
    a, f, r = (v['linked'][g] for g in ('all', 'first', 'repeat'))
    eq({k: f[k] + r[k] for k in a}, a, 'refusal partition')
    eq(a['sol'] + a['old'], n, 'specific notice total')
    eq(sum(a.values()), n, 'all notices')
    eq(sum(f.values()), v['approval_pools'], 'first per entire interval')
    eq(sum(r.values()), n - v['approval_pools'], 'repeat per entire interval')
    require(v['approval_mints'] <= v['approval_pools'] <= v['unique_pools'] <= v['reviews'], 'pooled identities')
    require(v['approval_pools'] <= n <= v['mandatory'] <= v['risk'] <= v['reviews'], 'role bounds')
    require(n <= v['tens'] <= v['reviews'], 'ten-vote count')
    for k in ('all_10', 'usable', 'reverse_below'):
        eq(v[k], n, 'reported all-approval claim')
    eq(v['history'], v['reviews'], 'clean history claim')


def check(data):
    eq(sorted(data), ['after_switch','excluded_reference_rows','matched_periods','screen','study'], 'root keys')
    eq(data['study'], digest('morning_brief/Revision.json'), 'revised method')
    revision = load('morning_brief/Revision.json')
    original = load('morning_brief/Design.json')
    require(revision['at'] > original['at'] > at('12:18'), 'retrospective timestamps')
    for name in ('morning_brief/Plan.md', 'morning_brief/Design.json', 'morning_brief/Reason.md',
                 'morning_brief/revision.py', 'first_cost/Summary-5.json', 'screen_size/Review-5.json',
                 'notice/Design.json', *(f'notice/Period-{i}.json' for i in range(3))):
        eq(revision['method'][name], digest(name), 'revision reference')
    a, s = data['after_switch'], data['screen']
    row(a, '01:21:16', '12:18')
    row(s, '02:00', '12:00')
    for k in s.keys() - {'linked','approval_size_micro','start','end'}:
        require(a[k] >= s[k], 'subset count')
    for inner, outer in ((s['linked']['all'], a['linked']['all']), (s['approval_size_micro'], a['approval_size_micro'])):
        require(Counter(inner) <= Counter(outer), 'subset distribution')
    sizes = Counter()
    screen = load('screen_size/Review-5.json')
    first = load('first_cost/Summary-5.json')
    edge_reviews, verified, approvals = 0, 0, []
    for i in range(5):
        names = (f'screen_size/Block-{i}.json', f'first_cost/Block-{i}.json', f'edge/block-{i+1}.json')
        b, aux, edge = map(load, names)
        eq([digest(names[0]),digest(names[1])], [screen['ids'][i],first['ids'][i]], 'two-hour release hashes')
        eq(aux['parent'], digest(names[0]), 'matching release')
        e = edge['summary']
        eq(edge['pin'], digest('edge/Design.json'), 'edge method')
        for v in (b, aux, e):
            eq([v['start'],v['end']], [s['start']+7200*i,s['start']+7200*(i+1)], 'two-hour clock')
        scan = b['result']['scan']
        eq({k:scan[k] for k in ('rows','pools','gap_ceiling','exclusions')},
           dict(rows=e['scanned'],pools=e['pools'],gap_ceiling=e['max_gap_seconds'],exclusions=e['excluded']),
           'overlapping screen and price study columns')
        eq([e['integrity'],e['eligible'],e['history_missing']], [True,scan['rows'],0], 'qualifying histories')
        wrapped = aux['counts']['all_approvals']['wrapped']
        eq([wrapped['n'],sum(wrapped['plans'].values()),wrapped['recorded'].get('bound',0)], [scan['approvals']]*3, 'approval quote totals')
        sizes.update({p[1:]:n for p,n in wrapped['plans'].items()})
        edge_reviews += e['scanned']
        verified += e['eligible']
        approvals.append(scan['approvals'])
    eq(s['approval_size_micro'], dict(sizes), 'proposal distribution')
    eq(s['approval_size_micro'], {k[1:]:v for k,v in first['counts']['all_approvals']['wrapped']['plans'].items()}, 'proposal summary')
    eq([s['reviews'],s['history'],s['approvals'],s['usable']],
       [edge_reviews,verified,sum(approvals),first['counts']['all_approvals']['wrapped']['recorded']['bound']], 'screen columns')
    notice_counts, notice_exclusions = [], []
    for i in range(3):
        notice = load(f'notice/Period-{i}.json')
        parent = load(f'approval_path/Block-{i}.json')
        groups = load(f'approval_groups/Groups-{i}.json')
        eq([notice['i'],parent['index'],groups['i']], [i]*3, 'notice number')
        eq([notice['from_utc'],notice['until_utc']], [at('00:30')+10800*i,at('03:30')+10800*i], 'notice timing')
        eq([parent['start'],parent['end']], [notice['from_utc'],notice['until_utc']], 'parent timing')
        eq(notice['public'], digest(f'approval_path/Block-{i}.json'), 'parent digest')
        eq(groups['block'], notice['public'], 'group parent digest')
        eq(groups['notice'],digest(f'notice/Period-{i}.json'),'group notice digest')
        counts = notice['counts']
        eq({k:counts['first'][k]+counts['repeat'][k] for k in counts['all']},counts['all'],'notice columns')
        n = sum(counts['all'].values())
        eq([n, sum(counts['first'].values()), n], [groups['values']['approvals'], groups['values']['pools'], parent['result']['approvals']], 'prior release counts')
        notice_counts.append(counts['all'])
        notice_exclusions.append(parent['result']['audit'].get('reference_or_other',0))
    eq(data['matched_periods'], len(notice_counts), 'available notice periods')
    eq(data['excluded_reference_rows'],sum(notice_exclusions), 'prior exclusion bucket')
    eq(load('visits/window-2.json')['summary']['excluded'],{'reference_or_other':sum(notice_exclusions)},'broad prior exclusion bucket')
    day = load('day/reviews-07.json')['visits']
    eq([day['start'],day['end'],day['all']['stored_approvals']], [at('09:30'),at('11:30'),0], 'empty approval tail')
    eq(approvals[3],0,'empty approval bridge')
    overlap = sum(approvals[:3])
    pairs = load('quote_lots/Total-5.json')
    for i in range(5):
        v = load(f'quote_lots/Pair-{i}.json')
        eq(digest(f'quote_lots/Pair-{i}.json'),pairs['ids'][i], 'pair release')
        eq([v['start'],v['end']],[at('01:30')+7200*i,at('03:30')+7200*i],'pair timing')
    eq(pairs['available']['scan']['approved'],overlap,'independent wider coverage')
    missing_role = load('visits/window-4.json')['summary']
    eq([missing_role['start'],missing_role['end']], [at('04:00'),at('05:30')], 'voting witness')
    witness = missing_role['all']
    eq([witness['histogram'][10:], witness['stored_approvals'], witness['actual_pattern']], [[1,0,0],0,0], 'one ten missing the required pattern')
    eq([v['tens'] - v['approvals'] for v in (a,s)],[1,1],'claimed excess ten')
    return dict(screen_matching_counts=dict(rows=edge_reviews,history=verified,approvals=approvals,proposals=dict(sizes)),
                earlier_notices=notice_counts,conditional_shared_approvals=overlap,
                longer_minus_screen={k:a[k]-s[k] for k in ('reviews','approvals','risk','mandatory','tens')},
                durations_seconds={k:data[k]['end']-data[k]['start'] for k in ('after_switch','screen')})


if __name__ == '__main__':
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B required')
    eq(load(PREFIX+'Seal.json')['plan'],digest(PREFIX+'Plan.md'),'plan')
    digest(PREFIX+'verify.py')
    original = load('morning_brief/Counts.json')
    proof = check(original)
    cases = []
    for reason in ('proposal distribution','clock','count integer','refusal partition'):
        fake = deepcopy(original)
        v = fake['screen']
        if reason == 'proposal distribution':
            v['approval_size_micro']['420000'] -= 1
            v['approval_size_micro']['820000'] += 1
        elif reason == 'clock':
            v['end'] -= 1
        elif reason == 'count integer':
            v['approval_size_micro']['620000'] = True
        else:
            v['linked']['repeat']['sol'] -= 1
            v['linked']['repeat']['old'] += 1
        try:
            check(fake)
        except ValueError as ex:
            eq(str(ex), reason, 'control rejected for wrong reason')
            cases.append(reason)
        else:
            raise ValueError('published count control unexpectedly passed')
    proof['rejected_controls'] = cases
    proof['counts_sha256'] = digest('morning_brief/Counts.json')
    for name, result in [('Inputs.json',hashes),('Proof.json',proof)]:
        target = HERE/name
        body = (json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
        if target.exists():
            eq(sha256(target.read_bytes()).hexdigest(),sha256(body).hexdigest(),'changed output')
        else:
            with target.open('xb') as out:
                out.write(body)
    print(json.dumps(proof,indent=2))
