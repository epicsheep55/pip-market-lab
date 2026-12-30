"""PIP-186 independent replay. Run in Python 3.12 isolated mode, with -I -S -B."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import groupby
from math import floor
from pathlib import Path
from struct import Struct
import json
import sys


HERE = Path(__file__).resolve().parent
HOME = HERE.parents[2]
HOUR = 3600
START = 8_000_000
BAR = Struct('<7d')
COSTS = {'standard': (20, 3100), 'stress': (50, 6200)}
PHASES = ['explore', 'validation', 'later']
CANCELS = {('solana', i, 'validation'): (1773187200, 'WIFUSDC', 620000) for i in (8, 9)}
LEAD_HASH = '715833a1aabad88fb28c63392e6ab28a33bd580485eb15b2a96e447f538e4290'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def dump(name, obj):
    path = HERE / name
    body = (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
    if path.exists():
        assert body == path.read_bytes(), f'Preserved original {name}, output changed'
    else:
        path.write_bytes(body)
    return digest(path)


def check_sources():
    assert sys.version_info[:2] == (3, 12)
    assert __debug__
    assert digest(HERE.parent / 'Plan.md') == LEAD_HASH
    pins = json.loads((HERE / 'Pins.json').read_bytes())
    for path, expected in pins.items():
        assert expected == digest(HOME / path), path
    protocol = json.loads((HOME / 'protocol.json').read_bytes())['data']
    assert protocol['spec'] == pins['Study.md']
    assert protocol['start'] == START
    for key, bp, fee in protocol['scenarios'][:2]:
        assert COSTS[key] == (bp, fee)
    for basket, marks in protocol['sources'].items():
        for suffix, expected in marks.items():
            assert expected == pins['inputs/' + basket + '.' + suffix]
    return pins, protocol


def month(value):
    return int(datetime.strptime(value, '%Y-%m').replace(tzinfo=timezone.utc).timestamp())


def ticket(cash, fee):
    budget = min(820000, cash // 10) - 2 * fee
    return min(620000, 10000 * (budget // 10000))


def sale(size, ratio, cost):
    bp, fee = COSTS[cost]
    leg = (10000 - bp) / 10000
    return floor(size * ratio * leg ** 2) - size - 2 * fee


@dataclass(frozen=True)
class Point:
    decision: int
    asset: str
    stake: int
    close: int | None
    ratio: float | None
    kind: str

    def net(self, cost):
        assert self.close is not None and self.ratio is not None
        return sale(self.stake, self.ratio, cost)


class Tape:
    def __init__(self, basket):
        base = HOME / 'inputs' / basket
        meta = json.loads(base.with_suffix('.json').read_bytes())
        self.raw = base.with_suffix('.bin').read_bytes()
        self.symbols = meta['symbols']
        self.origin = meta['start']
        self.width = meta['hours']
        assert len(self.raw) == BAR.size * len(self.symbols) * self.width
        assert meta['sha'] == sha256(self.raw).hexdigest()
        self.sol = next(s for s in self.symbols if s.startswith('SOL'))
        self.features = {}
        for line in base.with_suffix('.jsonl').read_bytes().splitlines():
            index, mood, features = json.loads(line)
            stamp = self.origin + index * HOUR
            self.features[stamp] = (mood, {s: f for s, f in zip(self.symbols, features, strict=True) if f is not None})

    def bar(self, symbol, stamp):
        index, remainder = divmod(stamp - self.origin, HOUR)
        assert not remainder and 0 <= index < self.width
        offset = index + self.width * self.symbols.index(symbol)
        return BAR.unpack_from(self.raw, BAR.size * offset)

    def control(self, start, end, cost):
        buy = self.bar(self.sol, start + HOUR)[0]
        sell = self.bar(self.sol, end - HOUR)[0]
        assert min(buy, sell) > 0
        return sale(620000, sell / buy, cost)

    def price(self, symbol, decision, duration):
        entry = decision + HOUR
        buy = self.bar(symbol, entry)[0]
        if buy == 0:
            return 'no_entry', entry, None
        assert buy > 0
        stop = buy * 0.85
        target = entry + duration * HOUR
        for stamp in range(entry, target + HOUR, HOUR):
            opening, _, low, *_ = self.bar(symbol, stamp)
            if opening <= 0 or low <= 0:
                return 'unpriced', stamp, None
            if stamp == target:
                return 'time', stamp, opening / buy
            if low <= stop:
                return 'stop', stamp, min(stop, opening) / buy
        raise AssertionError('no terminal event')


def original(tape, duration, item):
    key = item['group'], item['id'], item['phase']
    start, end = month(item['start']), month(item['end'])
    assert (item['bps'], item['fee']) == COSTS['standard']
    assert tape.control(start, end, 'standard') == item['hold_sol']
    audit = Counter(item['audit'])
    rows = {r[0]: r for r in item['trades']}
    assert len(rows) == item['n'] == len(item['trades'])
    missing = item['unresolved']
    if missing:
        assert missing['decision'] not in rows
        rows[missing['decision']] = None
    assert audit['unpriced'] == int(bool(missing))
    assert audit['no_entry'] == int(key in CANCELS)
    if key in CANCELS:
        stamp, _, _ = CANCELS[key]
        assert stamp not in rows
        rows[stamp] = 'no_entry'
    assert audit['signals'] - audit['overlap'] - audit['window_end'] == len(rows), (key, audit)
    ordered = []
    initial = START
    previous_exit = -1
    for d, row in sorted(rows.items()):
        assert start <= d < end and d % (6 * HOUR) == 0 and previous_exit <= d
        if row == 'no_entry':
            _, symbol, size = CANCELS[key]
        elif row is None:
            symbol, size = missing['asset'], missing['size']
            assert missing['entry'] == d + HOUR
        else:
            stamp, symbol, entry, end_stamp, event, size, rounded, amount, cash = row
            assert stamp == d and entry == d + HOUR
        assert size == ticket(initial, 3100) and size >= 420000, (key, d, size, initial)
        mood, choices = tape.features[d]
        assert len(choices) >= 4 and symbol in choices
        kind, final, ratio = tape.price(symbol, d, duration)
        assert final < end
        previous_exit = final
        if row == 'no_entry':
            assert kind == 'no_entry' and symbol == 'WIFUSDC'
        elif row is None:
            assert kind == 'unpriced' and final == missing['unknown']
        else:
            assert kind == event and end_stamp == final, (key, d, end_stamp, event, final, kind)
            assert abs(ratio - rounded) <= 5.1e-13
            net = sale(size, ratio, 'standard')
            assert net == amount, (key, d, net, amount, ratio, size)
            initial += net
            assert initial == cash
        ordered.append(Point(d, symbol, size, final if ratio is not None else None, ratio, kind))
    assert initial - START == item['closed_net']
    closed = [p.net('standard') for p in ordered if p.close is not None]
    assert sum(n > 0 for n in closed) == item['wins']
    assert (None if missing else sum(closed)) == item['net']
    assert sum(closed) - max(closed, default=0) == item['without_best']
    assert sum(p.kind == 'time' for p in ordered) == audit['time']
    assert sum(p.kind == 'stop' for p in ordered) == audit['stop']
    return ordered


def collect(pins, protocol):
    inputs = {b: Tape(b) for b in protocol['periods']}
    schedule = {}
    for index in range(1, 13):
        file = HOME / 'run01' / f'arm-{index:02d}.json'
        account = json.loads(file.read_bytes())
        assert account['arm'] == index and account['plan'] == pins['protocol.json']
        assert set(account['books']) == set(inputs)
        for group, book in account['books'].items():
            assert book['id'] == index
            duration = book['duration']
            assert duration == protocol['hours'][index - 1]
            values = [o for o in book['outcomes'] if o['scenario'] == 'standard']
            assert [v['phase'] for v in values] == PHASES
            assert [v['start'] for v in values] + [values[-1]['end']] == protocol['periods'][group]
            for j, record in enumerate(values):
                assert record['end'] == protocol['periods'][group][j + 1]
                key = f'{group}/{index:02d}/{record["phase"]}'
                pts = original(inputs[group], duration, record)
                sol = {c: inputs[group].control(month(record['start']), month(record['end']), c) for c in COSTS}
                schedule[key] = pts, sol
    assert len(schedule) == 72
    return schedule


def decide(point, archive):
    # No phase-specific reset. The five nearest earlier decisions by ticket are
    # selected before looking at proceeds or at whether the filter admitted them.
    prior = [x for x in archive if x.stake == point.stake and x.decision < point.decision][-5:]
    if len(prior) != 5:
        return 'cold'
    if any(x.close is None or x.close >= point.decision or x.ratio is None for x in prior):
        return 'unavailable'
    return 'skip' if sum(x.net('standard') for x in prior) < 0 else 'keep'


def mutate(point, cutoff):
    # Affect every opening and sale at or beyond the decision, including unknown
    # later outcomes. A previously pending exit stays on/after the cutoff.
    if point.decision + HOUR >= cutoff:
        return replace(point, ratio=1e4, close=cutoff, kind='time')
    if point.close is None or point.close >= cutoff:
        return replace(point, ratio=1e-4, close=cutoff + HOUR, kind='time')
    return point


def choose(schedule):
    result = {}
    stats = Counter()
    for _, group in groupby(schedule, key=lambda k: k.rsplit('/', 1)[0]):
        keys = list(group)
        all_rows = [p for k in keys for p in schedule[k][0]]
        assert all(a.decision < b.decision for a, b in zip(all_rows, all_rows[1:]))
        for k in keys:
            choices = []
            for p in schedule[k][0]:
                status = decide(p, all_rows)
                projected = [mutate(x, p.decision) for x in all_rows]
                assert status == decide(mutate(p, p.decision), projected)
                choices.append([p.decision, status])
                stats[status] += 1
            result[k] = choices
    return result, dict(stats)


class ChangedTape:
    """Virtual bars for an adversarial future. Never modify a source file."""
    def __init__(self, tape, cutoff):
        self.source = tape
        self.cutoff = cutoff
        self.replaced = 0

    def bar(self, symbol, stamp):
        bar = self.source.bar(symbol, stamp)
        if stamp < self.cutoff:
            return bar
        self.replaced += 1
        opening = (bar[0] or 1.0) * 1.51
        # Even a canceled opening is now priced and has a sharp intrahour loss.
        return (opening, opening * 1.09, opening * .61, opening * .72, 1., 1., .5)


def raw_challenge(schedule, choices, protocol):
    tapes = {b: Tape(b) for b in protocol['periods']}
    checks = Counter()
    for _, group in groupby(schedule, key=lambda k: k.rsplit('/', 1)[0]):
        history = defaultdict(list)
        for key in group:
            name, index, _ = key.split('/')
            duration = protocol['hours'][int(index) - 1]
            for point, (stamp, lab) in zip(schedule[key][0], choices[key], strict=True):
                assert point.decision == stamp
                tape = ChangedTape(tapes[name], stamp)
                # Rebuild the current order and the five preceding decision slots
                # from the bars. This second selector reads no future rows at all.
                kind, time, ratio = Tape.price(tape, point.asset, stamp, duration)
                assert tape.replaced and kind == 'stop' and time == stamp + HOUR
                checks['altered_current_openings'] += 1
                if point.ratio is None or abs(ratio - point.ratio) > 1e-12 or point.close != time:
                    checks['altered_current_outcomes'] += 1
                window = history[point.stake][-5:]
                priceable = []
                for prev in window:
                    assert prev.decision < stamp
                    event, exit_stamp, ratio = Tape.price(tape, prev.asset, prev.decision, duration)
                    checks['preceding_slots_repriced'] += 1
                    if event in ('stop','time') and exit_stamp < stamp:
                        priceable.append(sale(prev.stake, ratio, 'standard'))
                    elif event in ('stop','time'):
                        checks['pending_slots'] += 1
                    else:
                        checks[event + '_slots'] += 1
                if len(window) < 5:
                    actual = 'cold'
                elif len(priceable) < 5:
                    actual = 'unavailable'
                elif sum(priceable) >= 0:
                    actual = 'keep'
                else:
                    actual = 'skip'
                assert actual == lab, (key, stamp, actual, lab)
                history[point.stake].append(point)
                checks['matching_choices'] += 1
                checks['virtual_future_bar_reads'] += tape.replaced
    return dict(checks)


def fund(points, labels, cost, apply_filter):
    free = START
    booked = []
    halt = 'complete'
    failed = None
    for p, (d, lab) in zip(points, labels, strict=True):
        assert d == p.decision
        if apply_filter and lab == 'skip':
            continue
        if not (420000 <= p.stake <= ticket(free, COSTS[cost][1])):
            halt, failed = 'capacity', d
            break
        if p.kind == 'no_entry':
            continue
        if p.close is None:
            halt, failed = 'unknown', d
            break
        amount = p.net(cost)
        booked.append(amount)
        free += amount
    total = free - START
    assert total == sum(booked)
    ledger = {'status': halt, 'n': len(booked), 'net': total,
              'wins': sum(x > 0 for x in booked)}
    details = {'halt': failed, 'without_win': total - max([0] + booked),
               'without_largest': total - max(booked, default=0)}
    return ledger, details


def expectation(points, choices):
    # Uniform subset of eligible closed sales within one phase and exact stake.
    fixed = 0
    buckets = defaultdict(list)
    for p, (d, state) in zip(points, choices, strict=True):
        assert d == p.decision
        if p.close is None:
            continue
        value = p.net('standard')
        if state in {'cold', 'unavailable'}:
            fixed += value
        else:
            buckets[p.stake].append((value, int(state == 'keep')))
    mean = Fraction(fixed)
    for rows in buckets.values():
        proceeds, retained = zip(*rows)
        mean += Fraction(sum(proceeds) * sum(retained), len(rows))
    return [mean.numerator, mean.denominator]


def synthetic():
    assert sale(620000, 1, 'standard') == -8678
    assert sale(620000, 1, 'stress') == -18585
    assert ticket(6262000, 3100) == 620000
    assert ticket(6261999, 3100) == 610000
    assert ticket(6262000, 6200) == 610000
    step = 100 * HOUR
    base = [Point(step * i, 'A', 620000, step * i + HOUR * 10, 1, 'time') for i in range(8)]
    assert decide(base[4], base) == 'cold'
    assert decide(base[5], base) == 'skip'
    for n in (None, base[5].decision, base[5].decision + 1):
        assert decide(base[5], [replace(base[0], close=n), *base[1:]]) == 'unavailable'
    for kind in ('no_entry', 'unpriced'):
        missing = replace(base[3], close=None, ratio=None, kind=kind)
        assert decide(base[6], [*base[:3], missing, *base[4:]]) == 'unavailable'
    assert decide(replace(base[5], stake=610000), base) == 'cold'
    assert decide(replace(base[5], asset='B'), base) == 'skip'
    # An earlier skipped gain must still appear once it would be observable.
    skip_win = replace(base[5], ratio=1.5)
    common = base[:5] + [skip_win] + base[6:]
    assert decide(skip_win, common) == 'skip'
    assert decide(base[6], common) == 'keep'
    zero_ratio = (626200.5 / 620000) / .998**2
    zero_set = [replace(p, ratio=zero_ratio) for p in base]
    assert all(p.net('standard') == 0 for p in zero_set)
    assert decide(zero_set[5], zero_set) == 'keep'
    assert decide(base[5], [replace(x, ratio=2) if x.decision >= base[5].decision else x for x in base]) == 'skip'
    # Unknown exit vs skipped position and inability before a canceled order.
    unavailable = replace(base[0], close=None, ratio=None, kind='unpriced')
    assert fund([unavailable], [[0, 'cold']], 'standard', True)[0]['status'] == 'unknown'
    assert fund([unavailable], [[0, 'skip']], 'standard', True)[0]['status'] == 'complete'
    loss = [replace(x, ratio=.001) for x in base[:3]]
    cancelled = replace(base[3], close=None, ratio=None, kind='no_entry')
    assert fund([*loss, cancelled], [[p.decision, 'cold'] for p in base[:4]], 'standard', False)[0]['status'] == 'capacity'
    combo = [base[0], base[1], skip_win, replace(base[6], stake=610000)]
    flags = ['cold','keep','skip','skip']
    expected = Fraction(-8678) + Fraction(skip_win.net('standard') - 8678, 2)
    assert Fraction(*expectation(combo, [[x.decision,y] for x,y in zip(combo, flags)])) == expected


def score(schedule, labels):
    rows = {}
    details = {}
    for k, (points, sol) in schedule.items():
        choices = labels[k]
        row = {'decisions': choices, 'sol': sol['standard']}
        extra = {'sol_stress': sol['stress']}
        for name, cost, active in [('base','standard',False), ('memory','standard',True),
                                   ('stress_base','stress',False), ('stress_memory','stress',True)]:
            row[name], extra[name] = fund(points, choices, cost, active)
        row['without_win'] = extra['memory']['without_win']
        comparable = all(row[a]['status'] == 'complete' for a in ('base','memory'))
        row['equal_count'] = expectation(points, choices) if comparable else None
        rows[k], details[k] = row, extra
    return rows, details


def main(mode):
    pins, protocol = check_sources()
    synthetic()
    schedule = collect(pins, protocol)
    counts = Counter(p.kind for rows, sol in schedule.values() for p in rows)
    print('Synthetic tests and original ledger reproduction passed', dict(counts))
    if mode == 'original':
        return
    choices, stats = choose(schedule)
    proof = dump('Choices.json', {'decisions': choices, 'counts': stats, 'events': dict(counts)})
    print('Choices and forward changes passed', stats, proof)
    if mode == 'challenge':
        checks = raw_challenge(schedule, choices, protocol)
        print(checks, dump('Challenge.json', checks))
        return
    if mode == 'choices':
        return
    assert mode == 'score'
    rows, details = score(schedule, choices)
    print('Reconciliation', dump('Check.json', {'paths': rows}))
    print('Independent detail', dump('Details.json', {'paths': details}))
    for phase in PHASES:
        subset = [v for k,v in rows.items() if k.endswith('/'+phase)]
        compared = [v for v in subset if v['equal_count'] is not None]
        print(phase, len(compared), 'complete. Filtered better than original',
              sum(v['memory']['net'] > v['base']['net'] for v in compared),
              'positive', sum(v['memory']['net'] > 0 for v in compared),
              'above same-count', sum(v['memory']['net'] > Fraction(*v['equal_count']) for v in compared))
        print('Most closes', max(v['memory']['n'] for v in compared), 'Best net',max(v['memory']['net'] for v in compared))
        print({n:dict(Counter(v[n]['status'] for v in subset)) for n in ['base','memory','stress_base','stress_memory']})


if __name__ == '__main__':
    main(sys.argv[1])

