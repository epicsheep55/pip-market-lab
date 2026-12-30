"""PIP-131. Count coverage only in pinned run01. Never compute peer returns here."""
import ast
from collections import Counter
from hashlib import sha256
import json
from math import floor, isfinite
from pathlib import Path
import struct

LAB = Path(__file__).resolve().parents[2]
PROTOCOL = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
BAR = struct.Struct('<7d')


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def source(name, digest):
    path = LAB / name
    require(path == path.resolve(strict=True) and path.is_file(), 'path')
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, 'changed ' + name)
    return data


def active(row):
    o, h, l, c, q, n, b = row
    return (all(isfinite(v) for v in row) and 0 < l <= min(o,c) <= max(o,c) <= h
            and q > 0 and n > 0 and float(n).is_integer() and 0 <= b <= q)


def how(bars, horizon):
    require(all(active(b) for b in bars), 'missing selected bar')
    trigger = .85 * bars[0][0]
    for k, row in enumerate(bars[:horizon]):
        if row[2] <= trigger:
            require(k == len(bars) - 1, 'earlier stop')
            return 'opening_stop' if row[0] <= trigger else 'intrahour', min(.85, row[0] / bars[0][0])
    require(len(bars) == horizon + 1, 'early timed exit')
    return 'timed', bars[-1][0] / bars[0][0]


def support(bars):
    if not bars or not active(bars[0]) or not active(bars[-1]):
        return 'endpoint_missing'
    if not all(active(b) for b in bars):
        return 'interior_missing'
    return 'complete'


def cohort(supports):
    if not supports:
        return 'none'
    if 'endpoint_missing' in supports:
        return 'endpoint_missing'
    if 'interior_missing' in supports:
        return 'interior_missing'
    return 'complete'


def eligibility(features, syms, mood, arm, score, selected):
    usable = {i for i, row in enumerate(features) if row is not None}
    require(len(usable) >= 4, 'breadth')
    breadth = sum(features[i][2] > 0 for i in usable) / len(usable)
    ranked = {}
    for i in usable:
        value = score(arm, features[i], syms[i][:-4] in {'BNB','BTC','ETH','SOL'}, breadth, mood)
        if value is not None:
            ranked[i] = value
    require(min(ranked, key=lambda j:(-ranked[j], j)) == selected, 'selection')
    return usable - {selected}, set(ranked) - {selected}


def examine(group, config, books, score):
    pins = config['sources'][group]
    info = json.loads(source('inputs/' + group + '.json', pins['json']))
    names = info['symbols']
    sol = names.index('SOLUSDT' if group == 'majors' else 'SOLUSDC')
    quotes = source('inputs/' + group + '.bin', pins['bin'])
    size = info['hours']
    require(len(quotes) == len(names) * size * BAR.size and info['sha'] == pins['bin'], 'quotes')
    features = {}
    for line in source('inputs/' + group + '.jsonl', pins['jsonl']).splitlines():
        i, mood, feat = json.loads(line)
        require(i == 168 + len(features)*6 and len(feat) == len(names), 'features')
        features[i] = (mood, feat)

    def bar(j, t):
        require(0 <= t < size, 'time')
        return BAR.unpack_from(quotes, (j*size + t)*BAR.size)

    def at(t):
        i, rem = divmod(t-info['start'], 3600)
        require(rem == 0, 'alignment')
        return i

    rows = {}
    for arm in range(1, 13):
        book = books[arm][group]
        h = config['hours'][arm-1]
        require(book['duration'] == h, 'duration')
        case, = [x for x in book['outcomes'] if (x['phase'], x['scenario']) == ('later', 'standard')]
        require([case['group'], case['id'], case['bps'], case['fee']] == [group, arm, 20, 3100], 'case')
        require(case['n'] == len(case['trades']), 'count')
        label = 'prefix' if case['unresolved'] is not None else 'resolved'
        count = Counter(paths=1)
        cash = 8_000_000
        prior_exit = -1
        for d, name, a, z, reason, size_in, ratio, net, after in case['trades']:
            i, entry, exit = map(at, [d,a,z])
            require(prior_exit < i and entry == i+1 and entry <= exit <= entry+h, 'times')
            prior_exit = exit
            j = names.index(name)
            mood, feat = features[i]
            broad, qualified = eligibility(feat, names, mood, arm, score, j)
            seen = [[bar(jj,k) for k in range(entry,exit+1)] for jj in range(len(names))]
            typ, r = how(seen[j], h)
            require(reason == ('time' if typ == 'timed' else 'stop') and ratio == round(r,12), 'exit')
            stake = min(620_000, (min(820_000, cash//10) - 6200)//10000*10000)
            require(size_in == stake >= 420_000, 'size')
            require(net == floor(stake * (.998**2) * r) - stake - 6200 and after == cash + net, 'net')
            cash = after
            count['closed'] += 1
            count[typ] += 1
            count['same_bar'] += int(entry==exit)
            count['timed_below_trigger'] += int(typ == 'timed' and seen[j][-1][0] <= .85*seen[j][0][0])
            count['adjust_gross_micro'] += int(floor(stake*r) != floor(stake*ratio))
            count['sol_feature_absent'] += int(feat[sol] is None)
            count['sol_self' if j==sol else 'sol_other'] += 1
            count['sol_self_'+typ if j==sol else 'sol_other_'+typ] += 1
            if j != sol:
                count['sol_other_'+support(seen[sol])] += 1
            for key, peers in [('broad', broad), ('rule', qualified)]:
                status = cohort([support(seen[t]) for t in peers])
                count[key+'_'+status] += 1
                count[key+'_'+status+'_'+typ] += 1
                count[key+'_fewer_than_six'] += int(len(peers)<6)
        require(case['closed_net']==cash-8_000_000 and case['net']==(None if label=='prefix' else cash-8_000_000), 'net sum')
        rows[f'{arm:02}/{label}'] = count
    return rows


def main():
    config = json.loads(source('protocol.json', PROTOCOL))['data']
    receipt = json.loads(source('run01/receipt.json', RECEIPT))
    require(receipt['plan'] == PROTOCOL and sorted(x['worker'] for x in receipt['records']) == list(range(1,13)), 'records')
    source('Study.md', config['spec'])
    engine = {k:source('engine/'+k, sha) for k,sha in config['rules'].items()}
    # Use only the frozen per-arm scoring predicate. Rebuild ranking and clocks independently.
    predicate, = [n for n in ast.parse(engine['rules.py']).body if isinstance(n, ast.FunctionDef) and n.name == 'score']
    ns = {'__builtins__':{}}
    exec(compile(ast.Module(body=[predicate], type_ignores=[]), 'frozen_predicate', 'exec'), ns)
    books = {}
    for record in receipt['records']:
        arm = record['worker']
        data = json.loads(source(f'run01/arm-{arm:02}.json', record['sha']))
        require(data['arm']==arm and data['plan']==PROTOCOL, 'arm')
        books[arm] = data['books']
    paths, buckets = {}, {}
    for group in ('majors', 'solana'):
        rows = examine(group, config, books, ns['score'])
        for arm, row in rows.items():
            paths[group+'/'+arm] = row
            label = arm.split('/')[1]
            for key in ('all', label, group+'/'+label):
                buckets.setdefault(key,Counter()).update(row)
    return {'protocol':PROTOCOL, 'receipt':RECEIPT, 'coverage':buckets, 'by_path':paths}


if __name__=='__main__':
    print(json.dumps(main(), sort_keys=True, indent=2))

