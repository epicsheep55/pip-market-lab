"""Independent paper filter. Read only the pinned lab files. Times UTC seconds."""
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RECEIPT = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
PLAN = '715833a1aabad88fb28c63392e6ab28a33bd580485eb15b2a96e447f538e4290'
PROTOCOL = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
STAGES = ('explore', 'validation', 'later')
START = 8_000_000
HOUR = 3600


def decide(prior, current):
    """No current or later price input. Never replace an unusable history slot."""
    d = current['decision']
    events = {}
    for item in prior:
        if item['decision'] >= d:
            continue
        if any(item[k] != current[k] for k in ('group', 'arm', 'size')):
            continue
        t = item['decision']
        if t in events:
            raise ValueError('duplicate eligible time')
        events[t] = item
    if len(events) < 5:
        return 'cold'
    five = [events[t] for t in sorted(events, reverse=True)[:5]]
    if any(x['closed'] is None or x['closed'] >= d or x['net'] is None for x in five):
        return 'unavailable'
    return 'skip' if sum(x['net'] for x in five) < 0 else 'keep'


def need(ok, why='check failed'):
    if not ok:
        raise ValueError(why)


def h(p):
    return sha256(p.read_bytes()).hexdigest()


def pinned(path, want):
    need(path == path.resolve())
    data = path.read_bytes()
    need(sha256(data).hexdigest() == want, str(path))
    return data


def save(name, obj):
    p = HERE/name
    data = (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+'\n').encode()
    need(p.parent == HERE and p == p.resolve())
    if not p.exists():
        with p.open('xb') as fh:
            fh.write(data)
    need(p.read_bytes() == data, 'prior output changed')
    print(name, h(p))


def epoch(month):
    return int(datetime.fromisoformat(month+'-01').replace(tzinfo=timezone.utc).timestamp())


class Tape:
    def __init__(self, group, pins):
        def load(suffix):
            return pinned(ROOT/'inputs'/(group+'.'+suffix), pins[suffix])
        self.group = group
        m = json.loads(load('json'))
        self.raw = load('bin')
        self.start = m['start']
        self.n = m['hours']
        self.names = m['symbols']
        self.features = [json.loads(line) for line in load('jsonl').splitlines()]
        need(m['group'] == group and m['sha'] == pins['bin'] and len(self.names) == 7)
        need(len(self.raw) == self.n*7*56 and self.start + HOUR*self.n == m['end'])
        need([f[0] for f in self.features] == list(range(168, self.n, 6)))

    def bar(self, s, t):
        k, frac = divmod(t-self.start, HOUR)
        need(not frac and 0 <= k < self.n)
        return struct.unpack_from('<7d', self.raw, 56*(s*self.n+k))


def value_after(stake, ratio, stress=False):
    bp, fee = (50, 6200) if stress else (20, 3100)
    return math.floor(stake * ((10000-bp)/10000)**2 * ratio) - stake - 2*fee


def resolve(bar, t, j, duration):
    a = t + HOUR
    start = bar(j, a)[0]
    if start <= 0:
        return ('no_entry', a, None)
    b = a + duration*HOUR
    for k in range(a, b, HOUR):
        o, _, low, *_ = bar(j, k)
        if o <= 0:
            return ('unpriced', k, None)
        if low <= .85 * start:
            return ('stop', k, min(.85, o/start))
    close = bar(j, b)[0]
    return ('time', b, close/start) if close > 0 else ('unpriced', b, None)


def priced(bar, current, j, duration):
    kind, seen, ratio = resolve(bar, current['decision'], j, duration)
    return dict(current, kind=kind, closed=seen if ratio is not None else None,
                observed=seen, ratio=ratio,
                net=None if ratio is None else value_after(current['size'], ratio))


def schedule(tape, arm, stage, book, prior, rules):
    start, end = epoch(book['start']), epoch(book['end'])
    need(book['id'] == arm and book['group'] == tape.group and book['phase'] == stage)
    duration = rules.HOLD[arm-1]
    cash = START
    busy = -1
    events, trades = [], []
    audit = Counter()
    gap = None
    slots = 0
    for k, mood, row in tape.features:
        d = tape.start + k*HOUR
        if not start <= d < end:
            continue
        slots += 1
        if gap is not None:
            continue
        audit['reviews'] += 1
        j = rules.pick(arm, row, tape.names, mood)
        if j is None:
            continue
        audit['signals'] += 1
        if busy >= d:
            audit['overlap'] += 1
            continue
        if d + (duration+1)*HOUR >= end:
            audit['window_end'] += 1
            continue
        size = min(620000, (min(820000, cash//10)-6200)//10000*10000)
        if size < 420000:
            audit['too_small'] += 1
            continue
        current = dict(group=tape.group, arm=arm, decision=d, symbol=tape.names[j], size=size)
        gate = decide(prior, current)
        rec = priced(tape.bar, current, j, duration)
        rec['gate'] = gate
        events.append(rec)
        prior.append(rec)
        audit[rec['kind']] += 1
        if rec['kind'] == 'no_entry':
            continue
        if rec['kind'] == 'unpriced':
            gap = dict(decision=d, asset=rec['symbol'], entry=d+HOUR, unknown=rec['observed'], size=size)
            continue
        busy = rec['closed']
        cash += rec['net']
        trades.append([d, rec['symbol'], d+HOUR, busy, rec['kind'], size,
                       round(rec['ratio'], 12), rec['net'], cash])
    need(dict(audit) == book['audit'] and trades == book['trades'] and gap == book['unresolved'],
         f'schedule mismatch {arm} {tape.group} {stage}')
    need(cash-START == book['closed_net'] and book['net'] == (None if gap else cash-START))
    need(len(trades) == book['n'] and book['wins'] == sum(t[-2] > 0 for t in trades))
    audit.update({'no_signal':audit['reviews'] - audit['signals'], 'halted_unreviewed':slots-audit['reviews']})
    for k in ('time','stop','unpriced','no_entry','overlap','too_small','window_end'):
        audit[k] += 0
    need(audit['signals'] == len(events)+audit['overlap']+audit['window_end']+audit['too_small'])
    sol = next(i for i, s in enumerate(tape.names) if s.startswith('SOLUS'))
    a = tape.bar(sol, start+HOUR)[0]
    b = tape.bar(sol, end-HOUR)[0]
    solnet = value_after(620000, b/a) if min(a,b) > 0 else None
    stresssol = value_after(620000, b/a, True) if min(a,b) > 0 else None
    need(solnet == book['hold_sol'])
    return dict(label=rules.LABELS[arm-1], dates=[start,end], audit=dict(audit), events=events,
                gates=dict(Counter(q['gate'] for q in events)), original_unresolved=bool(gap),
                sol=solnet, stress_sol=stresssol)


def load():
    pinned(HERE/'Plan.md', PLAN)
    r = json.loads(pinned(ROOT/'run01/receipt.json', RECEIPT))
    need(r['plan'] == PROTOCOL)
    proof = json.loads(pinned(ROOT/'protocol.json', PROTOCOL))['data']
    for name in ('rules.py','tape.py','sim.py'):
        pinned(ROOT/'engine'/name, proof['rules'][name])
    sys.path.insert(0, str(ROOT/'engine'))
    import rules
    need(Path(rules.__file__).resolve() == ROOT/'engine'/'rules.py')
    need(list(rules.HOLD) == proof['hours'] and list(rules.LABELS) == proof['arms'])
    return r, proof, rules


def regenerate():
    receipt, proof, rules = load()
    paths = {}
    for group in ('majors', 'solana'):
        tape = Tape(group, proof['sources'][group])
        for tag in sorted(receipt['records'],key=lambda r:r['worker']):
            i = tag['worker']
            raw = json.loads(pinned(ROOT/f'run01/arm-{i:02}.json', tag['sha']))
            need(raw['arm'] == i and raw['plan'] == PROTOCOL)
            original = raw['books'][group]['outcomes']
            lookup = {(v['phase'],v['scenario']):v for v in original}
            need(len(lookup) == len(original) == 9)
            prior = []
            for stage in STAGES:
                name = f'{group}/{i:02}/{stage}'
                row = schedule(tape, i, stage, lookup[stage,'standard'], prior, rules)
                need(row['stress_sol'] == lookup[stage,'stress']['hold_sol'])
                paths[name] = row
    need(len(paths) == 72)
    save('Coverage.json', dict(method=h(Path(__file__)), plan=PLAN, protocol=PROTOCOL, receipt=RECEIPT, paths=paths))
    for stage in STAGES:
        batch = [v for name,v in paths.items() if name.endswith(stage)]
        print(stage, sum((Counter(v['audit']) for v in batch),Counter()),
              sum((Counter(v['gates']) for v in batch),Counter()))


if __name__ == '__main__':
    need(sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3,12))
    regenerate()
