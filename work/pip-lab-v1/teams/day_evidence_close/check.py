"""PIP-12 retrospective reconciliation. Read saved releases only, print JSON."""
import csv
import hashlib
import io
import json
import sys
import zipfile
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

if sys.version_info[:2] != (3, 12) or not sys.flags.dont_write_bytecode or not __debug__:
    raise RuntimeError("Use Python 3.12 -B with assertions enabled")
here = Path(__file__).resolve().parent
lab = here.parents[1]
day = int(datetime(2026, 12, 28, tzinfo=UTC).timestamp())
digests = {}


def raw(name, expected=None):
    data = (lab / name).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    assert expected is None or digest == expected, name
    digests[name] = digest
    return data


def read(name, expected=None):
    return json.loads(raw(name, expected))


def period(record, i, minute, length):
    start = day + 60 * (minute + i * length)
    assert (record['index'], record['start'], record['end']) == (i, start, start + 60 * length)
    return datetime.fromtimestamp(start, UTC).strftime('%H:%M')


def total(rows):
    result = Counter()
    for row in rows:
        result.update(row)
    return dict(result)


paths = read('approval_path/Summary-6.json')
notices = read('notice/Summary.json')
assert not paths['missing'] and paths['count'] == 6
blocks, refusals = [], []
for i in range(7):
    n_hash, p_hash = notices['hashes'][i].split('/')
    n = read(f'notice/Period-{i}.json', n_hash)
    b = read(f'approval_path/Block-{i}.json', p_hash)
    assert n['public'] == p_hash and (i == 0 or p_hash == paths['parts'][i - 1])
    assert (n['i'], n['from_utc'], n['until_utc']) == (i, b['start'], b['end'])
    assert b['through'] == b['end'] + 3600
    r, c = b['result'], n['counts']
    row = dict(eligible=r['entries'], approvals=r['approvals'], first=r['pools'],
               repeat=r['approvals'] - r['pools'])
    for group, size in [('first', row['first']), ('repeat', row['repeat']), ('all', row['approvals'])]:
        assert sum(c[group].values()) == c[group]['sol'] + c[group]['old'] == size
        for delay in ('quarter', 'later'):
            d = r[delay][group]
            paired = d['match'].get('paired', 0)
            assert paired + d['match'].get('absent', 0) == sum(d['match'].values()) == size
            assert d['quantity'].get('later_quote', 0) == paired
            assert d['quantity'].get('unavailable', 0) == size - paired
            assert sum(d['quantity'].values()) == size
            for policy in ('none', 'target', 'both'):
                for key in ('cash', 'exact'):
                    assert d[policy][key] == ({'unavailable': size} if size else {})
            if group in ('first', 'all'):
                row[delay + '_' + group + '_visits'] = paired
                row[delay + '_' + group + '_up_070'] = sum(d['chart'].get(k, 0) for k in ('p07','p2','p5','p10'))
                row[delay + '_' + group + '_usable'] = size - d['both']['exact'].get('unavailable', 0)
            if group == 'all':
                row[delay + '_endpoints'] = r[delay]['endpoints']
    assert Counter(c['all']) == Counter(c['first']) + Counter(c['repeat'])
    for delay in ('quarter', 'later'):
        for field in ('match', 'chart', 'quantity'):
            assert Counter(r[delay]['all'][field]) == Counter(r[delay]['first'][field]) + Counter(r[delay]['repeat'][field])
    # This audit includes the extra follow-up hour. Adjacent blocks overlap.
    row['excluded_including_extra_hour'] = r['audit'].get('reference_or_other', 0)
    blocks.append({'utc': period(b, i, 30, 180), **row})
    refusals.append(c)

for key, sample in [('earlier', refusals[:2]), ('new', refusals[2:])]:
    for group in ('all', 'first', 'repeat'):
        assert Counter(total([x[group] for x in sample])) == Counter(notices[key][group])
fresh = total([{k: v for k, v in r.items() if k not in ('utc', 'excluded_including_extra_hour')} for r in blocks[1:]])
for key in ('entries', 'approvals', 'pools'):
    assert paths['total'][key] == fresh[{'entries': 'eligible', 'pools': 'first'}.get(key, key)]
assert (fresh['eligible'], fresh['first'], fresh['repeat']) == (3522, 3, 4)
for delay in ('quarter', 'later'):
    for group in ('all', 'first'):
        ref = paths['total'][delay][group]
        assert fresh[delay + '_' + group + '_visits'] == ref['match']['paired']
        assert fresh[delay + '_' + group + '_up_070'] == ref['both']['gain'].get('unmatched', 0)
    assert fresh[delay + '_endpoints'] == paths['total'][delay]['endpoints']

# Two clocks. The first uses only the first hour for starts. The other uses both hours.
follow = read('followups/Checked-10.json')['inputs']
lots = read('quote_lots/Total-10.json', follow['quote_lots/Total-10.json'])
fit = read('quote_fit/Receipt-10.json')
size = read('screen_size/Review-10.json', fit['inputs']['screen_size/Review-10.json'])
cost = read('first_cost/Summary-10.json', fit['inputs']['first_cost/Summary-10.json'])
assert not lots['missing'] and cost['parent'] == digests['screen_size/Review-10.json']
quotes, sizes = [], []
for i in range(10):
    f = f'quote_lots/Pair-{i}.json'
    q = read(f, follow[f])
    g = f'quote_gaps/Gap-{i}.json'
    gap = read(g, follow[g])
    assert gap['source'] == lots['ids'][i] == digests[f]
    scan, a = q['outcome']['scan'], q['outcome']['groups']['approved']
    assert 0 <= a['anchors'] <= scan['first_approved'] <= scan['approved'] <= scan['rows']
    row = dict(utc=period(q, i, 90, 120), eligible=scan['rows'], approvals=scan['approved'],
               excluded=scan['excluded'].get('reference_or_other', 0),
               first_hour_approvals=scan['first_approved'], starts=a['anchors'])
    for delay in ('quarter', 'late'):
        step, check = gap['groups']['approved'][delay], a['checks'][delay]
        assert step['n'] == check['attempts'] == a['anchors']
        assert step['original'] == step['first'] == check['counts']
        assert step['availability'].get('none', 0) == step['n'] and step['rescued'] == 0
        assert set(step['visits']) <= {'later_quote', 'smaller'}
        assert set(step['first']) <= {'absent', 'later_quote'} and sum(step['first'].values()) == step['n']
        row[delay + '_absent'] = step['first'].get('absent', 0)
        row[delay + '_unpriced_visit'] = step['first'].get('later_quote', 0)
        row[delay + '_usable'] = step['n'] - step['availability'].get('none', 0)
    quotes.append(row)
    z = read(f'screen_size/Block-{i}.json', size['ids'][i])
    scan, a = z['result']['scan'], z['result']['groups']['approved']
    changed = a['profiles']['170_both']['fixed']
    assert set(changed) <= {'changed_stop', 'changed_mark_ok'}
    assert sum(changed.values()) == a['anchors'] == a['recorded'].get('bound', 0)
    sizes.append(dict(utc=period(z, i, 120, 120), eligible=scan['rows'], approvals=scan['approvals'],
                      excluded=scan['exclusions'].get('reference_or_other', 0),
                      first=a['anchors'], changed=sum(changed.values())))

assert all(x['eligible'] == 0 and x['excluded'] > 0 for x in quotes[6:] + sizes[6:])
for rows, keys, expected in [(quotes, ('eligible','excluded','approvals','first_hour_approvals','starts'), (4242,2693,9,8,4)),
                             (sizes, ('eligible','excluded','approvals','first','changed'), (4062,2847,9,4,4))]:
    assert tuple(sum(x[k] for x in rows) for k in keys) == expected
assert [fit[k] for k in ('rows','approvals','first','same','passed')] == [4062,9,4,0,0]
room = {k: cost['projections'][k]['wrapped']['s60_w170_n2_t0'] for k in ('approved','all_approvals')}
assert all(v['room'] == v['unknown'] == 0 for v in room.values())
assert [sum(v.values()) for v in room.values()] == [4, 9]

watch = read('watch_lots/Summary.json')
watch_rows = []
for i, (start, end) in enumerate(read('watch_lots/Design.json')['method']['windows']):
    w = read(f'watch_lots/Window-{i}.json', watch['parts'][i])
    assert w['state'] == 'measured' and w['window'] == i and w['utc'] >= end
    s, p = w['result']['scope'], w['result']['pairs']
    assert s['no_opening'] + s['no_guard'] + s['no_quote'] + p['starts'] == s['pools']
    assert p['starts'] == w['result']['detail']['at_50'] == p['absent'] + p['unpriced'] + p['smaller']
    assert p['exact'] == 0
    watch_rows.append(dict(utc=datetime.fromtimestamp(start, UTC).strftime('%H:%M'), reviews=s['rows'],
                           **{k:p[k] for k in ('starts','absent','unpriced','smaller','exact')}))
assert sum(w['reviews'] for w in watch_rows) == watch['total']['scope']['rows'] == 2607
for key in ('starts','absent','unpriced','smaller','exact'):
    assert sum(w[key] for w in watch_rows) == watch['total']['pairs'][key]

direct = read('direct_hour/Summary-10.json')
assert [i for i,x in enumerate(direct['inputs']) if x == 'missing'] == [5,6,7,8]
reasons = Counter()
assert {(x['block'], x['asset']) for x in direct['per_start']} == {
    (i, asset) for i in range(10) for asset in ('JUP','RAY','PYTH','WSOL')}
for x in direct['per_start']:
    i, asset = 2 * x['block'], x['asset']
    if direct['inputs'][i] == 'missing':
        assert x['code'] == 'start_missing'
    else:
        obs = read(f'direct_hour/Part-{i:02d}.json', direct['inputs'][i])['observations'][asset]
        assert obs['buy']['in_qty'] == 620000 and obs['immediate']['status'] == 'unpriced'
        assert x['code'] == 'buy_' + obs['buy']['status']
    if direct['inputs'][i+1] != 'missing':
        followup = read(f'direct_hour/Part-{i+1:02d}.json', direct['inputs'][i+1])
        assert followup['observations'][asset]['later']['status'] == 'unpriced'
    assert not x['cells']
    if asset != 'WSOL':
        reasons[x['code']] += 1
assert reasons == {'buy_other_pool':23, 'start_missing':6, 'buy_shape':1}
replay = read('repeat_cost/Replay-10.json')
assert replay['parent'] == digests['direct_hour/Summary-10.json']
r = replay['result']
assert r['eligible_trades'] == 0 and r['starting'] == 8 * r['scale']
variants = Counter()
for plan in r['plans'].values():
    for kind, policies in plan.items():
        for path in policies.values():
            variants[kind] += 1
            assert path['cash'] == path['closing'] == r['starting'] and not path['unresolved']
            assert all(path[k] == 0 for k in ('bought','sold','fees','deposits','principal','reuses','net'))
            assert len(path['paths']) == path['skips'] == 10
            assert all(step['outcome'] == 'no_purchase' for step in path['paths'])
assert variants == {'competing':48, 'same_choices':48}

# Separate historical references. Reprice the two field examples and count the spot pairs.
coverage = read('runs/day_close/Coverage.json')
out = '../../outputs/Pip-Leap/'
with zipfile.ZipFile(io.BytesIO(raw(out + 'Field/Checks.zip', coverage['field']))) as z:
    saved = json.loads(z.read('Quotes.json'))['rows']
net = {}
fee_micro = 2 * 50000 * Decimal('61.29') / 1000
assert fee_micro == 6129
for x in saved:
    if x['paired']:
        assert 1080 <= x['gap_seconds'] <= 1320 and x['lot'] > 0 and not x['same_labels']
        assert x['asset'] not in net and x['open']['reason'] == x['later']['reason'] == 'priced'
        net[x['asset']] = x['last'] - 620000 - int(fee_micro)
    else:
        assert x['last'] is None
assert len(saved) == 12 and net == {x['asset']:x['minimum_net_micro'] for x in coverage['examples']}
assert net == {'JUP':-17559,'RAY':-17720}
def table(name):
    data = raw(out + 'DayTwo/' + name, coverage['two'][name])
    return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
market, matched = table('Markets.csv'), table('Matched.csv')
screen = {x['symbol']: x for x in market if x['sample'] == 'screen'}
pilot = [x for x in market if x['sample'] == 'pilot']
assert len(screen) == 326 and len(pilot) == 8 and len(matched) == 120
assert min(Decimal(x['original_minimum']) for x in market) > Decimal('.82')
def ahead(x, entry):
    return Decimal(x['last_bid']) * Decimal('.998') > Decimal(x[entry])
priced = [x for x in matched if screen[x['leader']]['last_bid'] and screen[x['peer']]['last_bid']]
wins = {k:sum(ahead(screen[x[k]], 'second_ask') for x in priced) for k in ('leader','peer')}
assert len(priced) == 119 and wins == {'leader':7, 'peer':8}
assert all(Decimal(x['last_bid']) * Decimal('.998') < Decimal(x['original_ask']) for x in pilot)

print(json.dumps(dict(date_utc='2026-12-28', discovery=blocks[0], subsequent=blocks[1:],
                      subsequent_totals=fresh,
                      refusal_split={k:notices[k] for k in ('earlier','new')},
                      first_hour_quotes=quotes, sizing=sizes, ideal_room=room, watch_only=watch_rows,
                      direct_openings=reasons, replay_variants=variants, replay_cash_usd=r['starting']//r['scale'],
                      field_net_micro_usd=net, field_missing=len(saved)-len(net),
                      spot_priced=len(priced), spot_ahead=wins, pilot_below_cash=len(pilot),
                      sha256={**digests, 'check.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}),
                 indent=2, sort_keys=True))
