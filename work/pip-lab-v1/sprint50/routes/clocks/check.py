"""PIP-332. Offline interval sensitivity only. No trading or approval code."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
STUDY = LAB / 'live33/fixed/operator/study'
S, MS = 10**9, 10**6
KEYS = ('migration', 'market', 'buy', 'buy_done', 'sale', 'sale_done',
        'screen_review', 'review', 'buy_exp', 'sale_exp')
BASE = dict(zip(KEYS, (v*S for v in (101, 105, 135, 136, 146, 147, 180, 190, 200, 210))))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def prior(rel, expected):
    path = LAB / rel
    source = path.read_bytes()
    assert sha256(source).hexdigest() == expected
    env = {}
    exec(compile(source, str(path), 'exec'), env)
    return env


def reference():
    sealed = json.loads((STUDY/'Seals.json').read_bytes())
    obs = STUDY/'one/Observations.json'
    detail = STUDY/'one/Detail.json'
    assert digest(obs) == sealed[obs.name] == 'fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3'
    assert digest(detail) == sealed[detail.name] == 'a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f'
    cycles = json.loads(obs.read_bytes())['cycles']
    d = json.loads(detail.read_bytes())
    assignments = [(c, r) for c in cycles for r in c['rows'] if r['attempt'] is not None]
    selected = [(c, r) for c, r in assignments if r['amount'] == r['attempt']['amount'] == 500000
                and r['attempt']['method'] == 'order' and r['attempt']['bps'] == 74]
    assert len(assignments) == 5 and len(selected) == 1
    [(cycle, row)] = selected
    assert (cycle['position'], row['slot']) == (4, 3)
    at_slot = lambda item: (item['position'], item['slot']) == (4, 3)
    [request] = filter(at_slot, d['requests'])
    [attempt] = filter(at_slot, d['details'])
    assert request['kind'] == 'entry' and attempt['dispatches'] == 1 and attempt['measures'] is None
    assert row['attempt']['event'] == 'entry_refused' and row['attempt']['reason'] == 'entry_response'
    assert cycle['screen_us'] <= request['us'] <= cycle['review_us']
    assert request['ns'] <= attempt['finish_ns'] <= attempt['review_ns']
    return dict(profile='closed $10 reference', assignments=len(assignments), order_74_half_usdc=1,
                position=4, slot=3, result='entry_refused / entry_response',
                dispatch_to_review_utc_us=cycle['review_us']-request['us'],
                dispatch_to_review_monotonic_ns=attempt['review_ns']-request['ns'],
                complete_body_utc=None, reverse_requests=0, verified_pairs=0)


# Constraints use a - b <= d. The two expiries are optional only when
# explicitly null. A lost field remains unknown. These two historic readers
# together also require migration <= market <= first request.
def constraints(times):
    rules = [(a,b,0) for a,b in zip(KEYS[:7], KEYS[1:8])]
    rules += [('sale','buy',12*S)]
    for start in ('market','migration'):
        rules.extend((at,start,90*S) for at in ('screen_review','review'))
    for side in ('buy','sale'):
        rules.append(('review', side, 60*S))
        if times[side+'_exp'] is not None:
            rules.append(('review', side+'_exp', -1))
    return rules


def assess(times):
    if type(times) is not dict or set(times) != set(KEYS):
        return 'unknown'
    for key, value in times.items():
        if value is None and key.endswith('_exp'):
            continue
        if (type(value) is not tuple or len(value) != 2
                or not all(type(t) is int for t in value) or not 0 < value[0] <= value[1]):
            return 'unknown'
    rules = constraints(times)
    if all(times[a][1] - times[b][0] <= d for a,b,d in rules):
        return 'all'
    # Each edge requires a <= b + d. Starting at every upper endpoint,
    # tighten a until the greatest compatible assignment is found.
    upper = {k:v[1] for k,v in times.items() if v is not None}
    for _ in upper:
        changed = False
        for a,b,d in rules:
            if upper[a] > upper[b]+d:
                upper[a] = upper[b]+d
                if upper[a] < times[a][0]:
                    return 'none'
                changed = True
        if not changed:
            return 'some'
    return 'none'


def direct(t):
    m,k,b,br,s,sr,at,r,be,se = [t[key] for key in KEYS]
    return (m <= k <= b <= br <= s <= sr <= at <= r
            and s-b <= 12*S and r-b <= 60*S and r-s <= 60*S
            and r-m <= 90*S and r-k <= 90*S
            and (be is None or be > r) and (se is None or se > r))


def ranges(t, width=1):
    return {key:None if value is None else (value, value + width-1) for key,value in t.items()}


def enumerate_grid(t):
    good = 0
    for bits in product(range(2), repeat=len(KEYS)):
        point = {key:t[key]+bit for key,bit in zip(KEYS,bits)}
        good += direct(point)
    status = 'all' if good == 2**len(KEYS) else 'some' if good else 'none'
    assert status == assess(ranges(t, 2))
    return good


def projected(t, old):
    p = old['fixture']()
    for key in ('market','migration','review'):
        p[key+'_ms'] = t[key] // MS
    for side in ('buy','sale'):
        p[side]['requested_ms'] = t[side] // MS
        p[side]['received_ms'] = t[side+'_done'] // MS
        p[side]['expires_ms'] = t[side+'_exp'] // MS
    return p


def original(t, old):
    # Fictitious small seconds only. Verify against the archived reader at
    # this scale, where conversion via decimal text preserves single ns.
    screen = dict(at=t['screen_review']/S, migration_at=t['migration']/S)
    receipts = {}
    for side in ('buy', 'sale'):
        screen[side] = dict(at=t[side]/S, expires_at=t[side+'_exp']/S)
        receipts[side] = dict(requested_at=t[side]/S, received_at=t[side+'_done']/S)
    return old['check'](dict(screen=screen,receipts=receipts),t['review']/S)


def run():
    assert sys.version_info[:2] == (3,12) and __debug__
    diag = prior('progress50/execution/round55/disposition.py',
                 '52ec72667f6b5dc4d5933eafe050e73840a0c2f279bbc04292fcc126857281a1')
    clock = prior('progress50/execution/round27/quote_guard/rule.py',
                  '098fe4d5c3b2fc38ba699b6cf4aeade4f4ddbc9303333cb20d4108f442a4b644')
    twins = [
        ('completion_before_reverse',dict(buy_done=146*S),'buy_done','sale_before_buy_receipt'),
        ('request_spacing',dict(sale=147*S,sale_done=148*S),'sale','quote_spacing'),
        ('buy_age',dict(review=195*S,migration=106*S,market=108*S),'review','buy_age'),
        ('source_age',dict(migration=100*S),'review','migration_age'),
        ('explicit_expiry',dict(buy_exp=190*S),'buy_exp','buy_expired'),
        ('completion_by_review',dict(screen_review=147*S),'sale_done','sale_receipt_time'),
    ]
    samples = {}
    grid = {'interior':enumerate_grid(BASE)}
    for label, overrides, shift, expected in twins:
        a = BASE | overrides
        b = a | {shift:a[shift]+1}
        yes, no = (b,a) if label == 'explicit_expiry' else (a,b)
        assert direct(yes) and not direct(no)
        assert assess(ranges(yes)) == 'all' and assess(ranges(no)) == 'none'
        assert original(yes,clock) == () and original(no,clock) == (expected,)
        assert projected(a,diag) == projected(b,diag)
        projection = diag['classify'](projected(a,diag))
        assert projection['admissible'] == (label != 'explicit_expiry')
        assert not projection['live_authority'] and projection['official_credit'] == 0
        assert assess(ranges(a,MS)) == 'some'
        grid[label] = enumerate_grid(a)
        samples[label] = dict(shifted_field=shift,compatible_ns=yes[shift],incompatible_ns=no[shift],
                              original_failure=expected,projection_state=projection['state'],
                              interval_result='some')
    assert assess(ranges(BASE,MS)) == 'all'
    assert assess(ranges(BASE | dict(buy_exp=None,sale_exp=None),MS)) == 'all'
    assert assess(ranges(BASE | dict(buy_done=147*S),MS)) == 'none'
    # All individual inequalities look possible, but sale must be both
    # >= 146s + 5ns and <= 146s + 3ns in this fictitious timeline.
    joint = ranges(BASE | dict(buy_done=146*S+5, sale_done=146*S+3))
    joint['sale'] = (146*S,146*S+8)
    assert all(joint[a][0] - joint[b][1] <= d for a,b,d in constraints(joint))
    assert assess(joint) == 'none'
    assert not any(direct(BASE | dict(buy_done=146*S+5,sale=146*S+n,sale_done=146*S+3))
                   for n in range(9))
    for key in KEYS:
        bad = ranges(BASE)
        del bad[key]
        assert assess(bad) == 'unknown'
    for bad_time in (None,(1,0),(True,2),(0,1),(1,1.5),'3'):
        assert assess(ranges(BASE) | dict(sale=bad_time)) == 'unknown'
    grid['joint_boundaries'] = enumerate_grid(BASE | dict(
        migration=105*S,market=105*S,buy_done=147*S,sale=147*S,review=195*S,buy_exp=195*S))
    return dict(reference=reference(),synthetic_twins=samples,ns_grid_compatible_counts=grid,
                histories_per_grid=2**len(KEYS),joint_impossible='none',unknown_controls=16,
                verified_new_pairs=0,verified_sales=0,authority=False,
                source_sha256=digest(Path(__file__)),plan_sha256=digest(HERE/'Plan.md'))


if __name__ == '__main__':
    data = (json.dumps(run(),indent=2,sort_keys=True)+'\n').encode('ascii')
    if sys.argv[1:] == ['--save']:
        with (HERE/'Result.json').open('xb') as f:
            f.write(data)
    else:
        assert not sys.argv[1:] and data == (HERE/'Result.json').read_bytes()
    print(data.decode('ascii'))
