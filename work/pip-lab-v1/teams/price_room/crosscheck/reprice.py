"""PIP-190 independent replay. Read local public archives only and retain immutable outputs."""
import csv
import datetime as dt
import gzip
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import struct
import sys
import zipfile


HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
TEAMS = STUDY.parent
LAB = TEAMS.parent
PREV = TEAMS / 'skip_ceiling'
DATA = LAB / 'inputs'
RUN = LAB / 'run01'
USD = LAB.parent / 'pip-leap/architecture'
BTC = LAB.parent / 'pip-eight-evidence/macro-archive'
USDC = TEAMS / 'tape/output'
HOURLY = struct.Struct('<7d')
H = 3600
SEED = 8_000_000
LOT = 620_000
GRID = (0, 310, 3100, 6200)
RATES = (0, 10, 20, 50)
MONEY = ('cap', 'trim_cap', 'joint_cap', 'trim_joint_cap', 'budget_cap')
ROOT_HASH = 'a8f87ea0c6fa15ab946ed2cca6b9f02494b5bcc3c33b0af1386038b7e7040a05'
REVIEW_HASH = '89db115b067cb75f90ea7d68c9ea9260de032aa2cbde51d2e3383f5a044f137b'
PLAN_HASH = '6c235f328f5954a8e84b5242982308a461bc1ec4d3e209d3e657f4226a935657'


def ensure(ok, name):
    if not ok:
        raise ValueError(name)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def doc(path):
    return json.loads(path.read_bytes())


def write(name, payload):
    out = HERE / name
    ensure(out.parent == HERE and out.resolve() == out, 'unapproved path')
    data = (json.dumps(payload, sort_keys=True, allow_nan=False, indent=2) + '\n').encode()
    if not out.exists():
        with out.open('xb') as stream:
            stream.write(data)
    ensure(out.read_bytes() == data, 'different output ' + name)
    return digest(out)


def stamp(month):
    return int(dt.datetime.fromisoformat(month + '-01T00:00:00+00:00').timestamp())


def bind():
    ensure(digest(STUDY / 'Freeze.json') == PLAN_HASH, 'frozen plan')
    frozen = doc(STUDY / 'Freeze.json')
    for path, expected in frozen['design'].items():
        ensure(digest(STUDY / path) == expected, 'design ' + path)
    for path, expected in frozen['lab'].items():
        ensure(digest(LAB / path) == expected, 'lab evidence ' + path)
    ensure(digest(PREV / 'Receipt.json') == ROOT_HASH and
           digest(PREV / 'review/Agreement.json') == REVIEW_HASH, 'PIP-187 source')
    root = doc(PREV / 'Receipt.json')
    check = doc(PREV / 'review/Agreement.json')['bound']
    ensure(root['results'] == digest(PREV / 'Bounds.json') == check['lead'] == check['independent'],
           'original calendars')
    ensure(digest(PREV / 'Seal.json') == root['seal'], 'input seal')
    method = doc(PREV / 'Seal.json')['method']
    for file, expected in method['bindings'].items():
        ensure(digest(LAB / file) == expected, 'input ' + file)
    proto = doc(LAB / 'protocol.json')['data']
    first = doc(RUN / 'receipt.json')
    ensure(first['plan'] == digest(LAB / 'protocol.json') and proto['start'] == SEED and
           proto['spec'] == digest(LAB / 'Study.md'), 'Round 1 plan')
    for name in ('eco.py', 'sim.py', 'tape.py'):
        ensure(proto['rules'][name] == digest(LAB / 'engine' / name), 'execution convention')
    ensure(proto['scenarios'][:2] == [['standard',20,3100],['stress',50,6200]], 'Round 1 charges')
    for group, path in (('majors', USD / 'manifest.json'), ('solana', USDC / 'SHA256SUMS')):
        meta = doc(DATA / (group + '.json'))
        ensure(meta['source'] == digest(path), 'source manifest ' + group)
        ensure(meta['sha'] == digest(DATA / (group + '.bin')), 'price tape ' + group)
    return proto


def rebuild_tape():
    """Derive the prices from monthly Binance archives and the saved USDC exports."""
    tapes, report = {}, {}
    for group in ('majors', 'solana'):
        meta = doc(DATA / (group + '.json'))
        first, end, count = (meta[k] for k in ('start','end','hours'))
        ensure(end - first == H * count and len(meta['symbols']) == 7, 'tape span')
        markets = {s: {} for s in meta['symbols']}
        def append(s, t, fields):
            ensure(t % H == 0 and first <= t < end and t not in markets[s], 'duplicate or misplaced bar')
            op, hi, low, close, vol, n, took = fields
            ensure(all(math.isfinite(i) for i in fields) and 0 < low <= min(op,close) <= max(op,close) <= hi
                   and 0 <= took <= vol and n > 0 and n.is_integer() and vol > 0, 'bar sanity')
            markets[s][t] = fields

        if group == 'majors':
            sources = doc(USD / 'manifest.json')['sources']
            ensure(len(sources) == 175, 'monthly sources')
            for source in sources:
                sym, mon, file = (source[k] for k in ('symbol','month','file'))
                ensure(file == f'{sym}-1h-{mon}.zip' and sym in markets, 'source filename')
                path = (BTC if sym == 'BTCUSDT' else USD / 'archive') / file
                ensure(digest(path) == source['sha256'] and
                       path.with_suffix('.zip.CHECKSUM').read_text('ascii').split() == [source['sha256'], file],
                       'monthly digest ' + file)
                with zipfile.ZipFile(path) as archive:
                    ensure(archive.namelist() == [path.stem + '.csv'], 'monthly contents')
                    rows = list(csv.reader(io.StringIO(archive.read(path.stem + '.csv').decode('ascii'))))
                ensure(len(rows) == source['hours'] == source['bars'], 'monthly coverage')
                unit = 1000 if mon.startswith('2024-') else 1000000
                for i, raw in enumerate(rows):
                    t = stamp(mon) + H*i
                    ensure(int(raw[0]) == t*unit and int(raw[6]) == (t+H)*unit-1, 'timestamp units')
                    append(sym, t, tuple(float(raw[j]) for j in (1,2,3,4,7,8,10)))
            files = len(sources)
        else:
            expected = {row.split()[1]: row.split()[0] for row in
                        (USDC / 'SHA256SUMS').read_text('ascii').splitlines()}
            for sym in markets:
                path = USDC / (sym + '.csv.gz')
                ensure(digest(path) == expected[path.name], 'USDC digest')
                with gzip.open(path, 'rt', encoding='ascii', newline='') as f:
                    rows = csv.reader(f)
                    ensure(next(rows) == 't o h l c q n b'.split(), 'USDC columns')
                    for row in rows:
                        t = int(row[0])
                        if first <= t < end:
                            append(sym, t, tuple(map(float, row[1:])))
            files = len(markets)
        empty = (0.,)*7
        body = b''.join(HOURLY.pack(*bars.get(t, empty)) for bars in markets.values()
                        for t in range(first, end, H))
        ensure(body == (DATA / (group + '.bin')).read_bytes(), 'rebuilt tape ' + group)
        report[group] = dict(files=files, bytes=len(body), expected=len(markets)*count,
                             supplied=sum(map(len, markets.values())),
                             missing={sym: count-len(bars) for sym, bars in markets.items()})
        tapes[group] = markets
    return tapes, report


def realization(series, decision, duration):
    entry = decision + H
    latest = entry + duration*H
    if entry not in series:
        return 'canceled', entry, None, False
    basis = series[entry][0]
    for t in range(entry, latest + H, H):
        if t not in series:
            return 'unresolved', t, None, False
        op, _, low = series[t][:3]
        if t == latest:
            return 'time', t, op / basis, False
        if low <= basis*0.85:
            return 'stop', t, min(op / basis, 0.85), op < 0.85*basis
    raise AssertionError('missed expiration')


def margin(stake, ratio, rate):
    return math.floor(stake * ((10000-rate)/10000)**2 * ratio) - stake


def classify(missing, observed):
    if missing:
        return 'incomplete'
    return 'eligible' if observed >= 100 else 'too few'


def recheck_source(proto, tapes):
    index = doc(PREV / 'Bounds.json')
    original = doc(TEAMS / 'week_reference/Screen.json')
    ensure(set(index) == set(original), 'reference coverage')
    records, selected = {}, {}
    for arm in range(1, 13):
        raw = doc(RUN / f'arm-{arm:02d}.json')
        ensure(raw['arm'] == arm and raw['plan'] == digest(LAB / 'protocol.json'), 'ledger header')
        for group, book in raw['books'].items():
            span = proto['hours'][arm-1]
            ensure(book['duration'] == span and book['label'] == proto['arms'][arm-1], 'book settings')
            for ledger in book['outcomes']:
                phase = ledger['phase']
                if ledger['scenario'] != 'standard' or phase not in ('validation','later'):
                    continue
                key = f'{group}|{arm}|{phase}'
                expected = index[key]
                begin, end = stamp(ledger['start']), stamp(ledger['end'])
                i = 1 if phase == 'validation' else 2
                ensure([ledger['start'],ledger['end']] == proto['periods'][group][i:i+2], 'period ' + key)
                events, missing = [], []
                prior = begin - H
                cash = SEED
                tape = tapes[group]
                sales = iter(ledger['trades'])
                for row, choice in zip(expected['rows'], original[key]['events'], strict=True):
                    d, symbol, stake, reason, event, ordinary, higher = row
                    status = 'closed' if reason in ('time','stop') else reason
                    ensure(choice[:4] == [d,symbol,stake,status], 'original selection ' + key)
                    ensure(begin <= d < end and prior < d and d % (6*H) == 0 and
                           d + (span+1)*H < end, 'entry clock ' + key)
                    ensure(stake == LOT and stake+6200 <= min(820_000,cash//10), 'standard funding')
                    actual, when, ratio, gap = realization(tape[symbol], d, span)
                    ensure((reason, event) == (actual, when), 'event mismatch ' + key)
                    if ratio is None:
                        ensure(ordinary is None and higher is None, 'missing price assigned cash')
                        missing.append((d, reason, len(events)))
                        if reason == 'unresolved':
                            ensure(ledger['unresolved'] == dict(decision=d, asset=symbol, entry=d+H,
                                                              unknown=when, size=stake), 'unknown lot')
                            ensure(row == expected['rows'][-1], 'resumed after missing sale')
                        continue
                    p = margin(stake, ratio, 20) - 6200
                    q = margin(stake, ratio, 50) - 12400
                    ensure((p,q) == (ordinary,higher), 'reference charge ' + key)
                    cash += p
                    ensure(next(sales) == [d,symbol,d+H,event,reason,stake,round(ratio,12),p,cash],
                           'Round 1 cash/lot ' + key)
                    prior = event
                    events.append((d,symbol,stake,reason,event,ratio,gap))
                ensure(next(sales, None) is None and len(events) == ledger['n'] == expected['closed'],
                       'ledger sales ' + key)
                ensure(cash - SEED == ledger['closed_net'], 'settled cash')
                canceled = sum(reason == 'canceled' for _, reason, _ in missing)
                ensure(canceled == expected['canceled'] == ledger['audit'].get('no_entry',0), 'missing purchase')
                ensure(len(missing)-canceled == expected['unresolved'] == int(ledger['unresolved'] is not None),
                       'missing sale')
                ensure(expected['status'] == ('UNRESOLVED' if missing else 'COMPLETE') and
                       expected['prefix'] == (missing[0][2] if missing else len(events)) and
                       expected['first_gap'] == (missing[0][0] if missing else None), 'missing classification')
                status = classify(missing, len(events))
                records[key] = dict(closed=len(events), status=status, canceled=canceled,
                                    unknown=len(missing)-canceled, prefix=expected['prefix'],
                                    first_gap=expected['first_gap'], scheduled=len(expected['rows']),
                                    start=begin, end=end, source=expected['status'])
                ensure(len(expected['rows']) == expected['scheduled'] == original[key]['scheduled'],
                       'original schedule length')
                if status == 'eligible':
                    sol = tape['SOLUSDT' if group == 'majors' else 'SOLUSDC']
                    ensure(begin+H in sol and end-H in sol, 'SOL endpoint')
                    hold = sol[end-H][0]/sol[begin+H][0]
                    ensure(margin(LOT,hold,20)-6200 == ledger['hold_sol'], 'SOL standard')
                    ensure(expected['standard']['all_net'] == cash-SEED, 'standard aggregate')
                    ensure(expected['higher']['all_net'] == sum(margin(s,r,50)-12400
                                                                for d,a,s,w,t,r,g in events), 'higher aggregate')
                    records[key].update(stops=sum(e[3]=='stop' for e in events),
                                        adverse_open=sum(e[-1] for e in events),
                                        absent_sol_hours=sum(t not in sol for t in range(begin+H,end,H)))
                    selected[key] = (events, hold)
    ensure(set(records) == set(index) and len(records) == 48, 'scope')
    return selected, records


def drop_winner(items, fixed=0):
    top = max(items, key=lambda row: row[1])
    if top[1] - 2*fixed <= 0:
        return None, items
    return top, [row for row in items if row[0] != top[0]]


def balance(items, fixed):
    cash = SEED
    for date, change in items:
        if LOT + 2*fixed > 820_000 or 10*(LOT + 2*fixed) > cash:
            return None, date, cash
        cash -= LOT + fixed
        cash += LOT + change - fixed
    return cash, None, None


def last_passing(predicate):
    # Search an integer range without using the final sum as an estimate for the boundary.
    if not predicate(0):
        return None
    lower, upper = 0, 1
    while predicate(upper):
        lower, upper = upper, 2*upper
    while upper > lower + 1:
        trial = (lower + upper)//2
        if predicate(trial):
            lower = trial
        else:
            upper = trial
    return lower


def price_test(items, sol, joint):
    def level(f):
        active = sum(change - 2*f for t,change in items)
        return active - max(0,sol-2*f) if joint else active
    cap = last_passing(lambda f: level(f)>0)
    failed = 0 if cap is None else cap + 1
    good, bad = (None if cap is None else level(cap)), level(failed)
    ensure(bad <= 0 and (good is None or good > 0), 'profit tick')
    return cap, dict(pass_margin=good, failed_fee=failed, fail_margin=bad)


def funds_test(items):
    cap = last_passing(lambda f: balance(items,f)[0] is not None)
    failed = 0 if cap is None else cap+1
    no_cash, when, before = balance(items, failed)
    ensure(no_cash is None and when is not None and before is not None, 'budget tick')
    if cap is not None:
        cash, err, _ = balance(items, cap)
        ensure(err is None and cash == SEED + sum(change-2*cap for t, change in items), 'budget reconciliation')
    return cap, dict(failed_fee=failed, first_block=when, first_block_cash=before)


def at_rate(key, bp, items, sol):
    top, rest = drop_winner(items)
    ledger = dict(key=key, bp=bp, n=len(items), base=sum(v for t,v in items),
                  best=top[1] if top else 0, sol=sol)
    audit = dict(key=key, bp=bp, trim_n=len(rest), best_decision=top[0] if top else None)
    for seq, prefix in ((items,''),(rest,'trim_')):
        for joint,suffix in ((False,'cap'),(True,'joint_cap')):
            k = prefix + suffix
            ledger[k], audit[k] = price_test(seq, sol, joint)
        amount, trace = funds_test(seq)
        if prefix:
            audit['trim_budget_cap'] = amount
        else:
            ledger['budget_cap'] = amount
        audit[prefix + 'budget'] = trace
    return ledger, audit


def at_cost(key, bp, items, sol, f):
    top, rest = drop_winner(items, f)
    values = [v-2*f for t,v in items]
    net = sum(values)
    trim_net = sum(v-2*f for t,v in rest)
    cash, blocked, prior = balance(items,f)
    reduced, _, _ = balance(rest,f)
    n = len(items)
    debits = sum(LOT+f for _ in items)
    credits = sum(LOT+v-f for t,v in items)
    ensure(cash is None or cash == SEED+net, 'full funded')
    ensure(reduced is None or reduced == SEED+trim_net, 'reduced funded')
    ensure(net == credits-debits and trim_net == net-max([0]+values), 'debits or omission')
    return dict(key=key, bp=bp, f=f, n=n, base=sum(v for t,v in items), net=net,
                sol=sol-2*f, best=(top[1]-2*f) if top else 0, trim_n=len(rest), trim_net=trim_net,
                wins=sum(v>0 for v in values), losses=sum(v<0 for v in values), flat=values.count(0),
                debits=debits, credits=credits, funded_cash=cash, trim_funded_cash=reduced,
                first_block=blocked, first_block_cash=prior)


def limits(*caps):
    return None if None in caps else min(caps)


def joint_cases(envelope, boundaries):
    per_path = {(r['key'],r['bp']): r for r in envelope}
    audit = {(r['key'],r['bp']): r for r in boundaries}
    periods = {}
    for key, bp in per_path:
        pair, phase = key.rsplit('|', 1)
        periods.setdefault(pair,set()).add(phase)
    pairs = []
    for pair in sorted(periods):
        if periods[pair] != {'validation','later'}:
            continue
        for bp in range(51):
            ids = [(pair+'|'+phase,bp) for phase in ('validation','later')]
            first, second = (per_path[i] for i in ids)
            a, b = (audit[i] for i in ids)
            row = {name: limits(first[name], second[name]) for name in MONEY}
            row.update(pair=pair, bp=bp, trim_budget_cap=limits(a['trim_budget_cap'],b['trim_budget_cap']))
            row['funded_joint_cap'] = limits(row['joint_cap'],row['budget_cap'])
            row['trim_funded_joint_cap'] = (limits(row['trim_joint_cap'],row['trim_budget_cap'])
                                              if min(a['trim_n'],b['trim_n'])>=100 else None)
            pairs.append(row)
    return pairs


def report(selected, tapes):
    sales, grid, envelope, boundaries = [], [], [], []
    for key, (events, hold) in sorted(selected.items()):
        group = key.split('|')[0]
        for d, symbol, principal, reason, t, ratio, gap in events:
            bars = tapes[group][symbol]
            row = dict(key=key, decision=d, symbol=symbol, entry=d+H, sale=t, reason=reason,
                       stake=principal, entry_open=bars[d+H][0].hex(), sale_open=bars[t][0].hex(),
                       ratio=ratio.hex())
            for b in RATES:
                row[f'b{b}'] = margin(principal,ratio,b)
            sales.append(row)
        for bp in range(51):
            items = [(d, margin(size,r,bp)) for d,symbol,size,why,t,r,gap in events]
            sol = margin(LOT, hold, bp)
            line, proof = at_rate(key, bp, items, sol)
            envelope.append(line)
            boundaries.append(proof)
            if bp in RATES:
                for f in GRID:
                    case = at_cost(key, bp, items, sol, f)
                    for name, passed in (
                        ('cap',case['net']>0),('trim_cap',case['trim_net']>0),
                        ('joint_cap',case['net']>max(0,case['sol'])),
                        ('trim_joint_cap',case['trim_net']>max(0,case['sol'])),
                        ('budget_cap',case['funded_cash'] is not None)):
                        ensure((line[name] is not None and f<=line[name]) == passed, 'grid mismatch ' + name)
                    grid.append(case)
    return {'Sales.json': sales, 'Grid.json': grid, 'Envelope.json': envelope,
            'Boundaries.json': boundaries, 'Joint.json': joint_cases(envelope,boundaries)}


def cases():
    checks = []
    def ok(name, test):
        ensure(test, name)
        checks.append(name)
    market = {t*H: (100.,110.,95.) for t in range(5)}
    example = lambda changes: realization({**market, **changes}, 0, 3)
    ok('entry delayed and scheduled low ignored', example({0:(90.,90.,70.),4*H:(104.,120.,20.)}) ==
       ('time',4*H,1.04,False))
    ok('entry stop equality', example({H:(100.,101.,85.)}) == ('stop',H,0.85,False))
    ok('stop worse gap', example({2*H:(80.,81.,77.)}) == ('stop',2*H,0.8,True))
    ok('first stop wins', example({2*H:(100.,101.,82.), 3*H:(70.,72.,60.)}) ==
       ('stop',2*H,0.85,False))
    for hour, reason in ((1,'canceled'), (2,'unresolved'), (4,'unresolved')):
        tape = market.copy()
        del tape[hour*H]
        ok('gap hour ' + str(hour), realization(tape,0,3) == (reason,hour*H,None,False))
    ok('gapped prefix rejected', classify([1],112) == 'incomplete')
    ok('one short', classify([],99) == 'too few')
    ok('exact floor', classify([],100) == 'eligible')
    ok('zero profit tie', price_test([(0,1),(1,-1)],-1,False)[0] is None)
    ok('zero fixed only', price_test([(0,3),(1,-2)],-1,False)[0] == 0)
    ok('one tick to tie', price_test([(0,3),(1,1)],-1,False)[0] == 0)
    ok('SOL equality rejected', price_test([(0,4),(1,1)],5,True)[0] is None)
    ok('SOL also pays both fees', price_test([(0,8),(1,1)],6,True)[0] == 1)
    ok('earliest best positive wins', drop_winner([(0,5),(1,5),(2,0)])[0] == (0,5))
    ok('no winner after charge', drop_winner([(0,4),(1,2)],2)[0] is None)
    ok('drop costs with winner', at_cost('A',0,[(0,8),(1,6)],0,2)['trim_net'] == 2)
    ok('first purchase budget', funds_test([(0,100)])[0] == 90000)
    finite = [(0,-600000),(1,-600000),(2,-600000),(3,10000000)]
    ok('future sale cannot pay earlier entry', funds_test(finite)[0] == 0 and
       balance(finite,1) == (None,3,6199994))
    ok('unfunded arithmetic stays separate', at_cost('B',0,finite,0,1)['funded_cash'] is None)
    ok('no cap remains absent', limits(None,0) is None and limits(0,2) == 0)
    # Exhaustive direct enumeration tests the binary search including all tied rows.
    proofs = 0
    for n in (2,3,4):
        for seq in itertools.product((-2,0,1,2,6), repeat=n):
            rows = list(enumerate(seq))
            for sol in (-5,0,1,4):
                for joint in (False, True):
                    for omit in (False, True):
                        good = []
                        for f in range(6):
                            net = [change - 2*f for change in seq]
                            if omit and max(net)>0:
                                net.remove(max(net))
                            if sum(net)>0 and (not joint or sum(net)>sol-2*f):
                                good.append(f)
                        tested = drop_winner(rows)[1] if omit else rows
                        ensure(price_test(tested,sol,joint)[0] == max(good,default=None), 'strict toy limits')
                        proofs += 1
    return dict(tests=checks, exhaustive_cap_comparisons=proofs)


def main():
    ensure(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and
           sys.flags.isolated and sys.flags.no_site, 'Python 3.12 -B -I -S required')
    ensure(sys.argv[1:] in (['test'],['seal'],['run']), 'choose test, seal or run')
    proto = bind()
    fixtures = cases()
    print('Synthetic tests', len(fixtures['tests']), 'exhaustive comparisons', fixtures['exhaustive_cap_comparisons'])
    if sys.argv[1] == 'test':
        return
    code = HERE / 'Code.json'
    hashes = {file:digest(HERE/file) for file in ('../Freeze.json','Method.md','reprice.py')}
    if sys.argv[1] == 'seal' and not code.exists():
        write('Code.json', dict(sha256=hashes, checks=fixtures, utc=dt.datetime.now(dt.UTC).isoformat()))
    ensure(doc(code)['sha256'] == hashes and doc(code)['checks'] == fixtures, 'sealed calculation')
    if sys.argv[1] == 'seal':
        print('Sealed', digest(code))
        return
    prices, tape_report = rebuild_tape()
    selected, coverage = recheck_source(proto, prices)
    outputs = report(selected, prices)
    outputs.update({'Coverage.json': coverage, 'Prices.json': tape_report})
    receipts = {name: write(name,values) for name,values in outputs.items()}
    receipts[code.name] = digest(code)
    figures = {name:len(values) for name,values in outputs.items()}
    totals = {k:sum(a[k] for a in coverage.values()) for k in ('scheduled','canceled','closed','unknown')}
    totals.update(eligible=len(selected),
                  unique_sales=len({(s['entry'],s['sale'],s['symbol']) for s in outputs['Sales.json']}),
                  unique_entries=len({(s['entry'],s['symbol']) for s in outputs['Sales.json']}))
    write('Receipt.json',dict(sha256=receipts, rows=figures, totals=totals))
    print('Verified',figures,totals)


if __name__ == '__main__':
    main()
