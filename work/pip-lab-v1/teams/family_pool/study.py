"""Read pinned Round 1 public inputs only. Archived features must reproduce every completed-bar input."""
import hashlib
import json
import math
import struct
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from pool import require, H, START, RATES

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PROTOCOL = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
SCHEDULE = 'b71350adcbe47608de97e83bd1e5528b653ce77a156a04762469ef97adbed654'
UNIVERSES = {
    'majors': ['BNBUSDT', 'BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'TAOUSDT', 'XRPUSDT', 'ZECUSDT'],
    'solana': ['BONKUSDC', 'JUPUSDC', 'ORCAUSDC', 'PYTHUSDC', 'RAYUSDC', 'SOLUSDC', 'WIFUSDC']
}
MONTHS = {'majors': ('2025-08', '2026-02', '2026-08'),
          'solana': ('2025-12', '2026-06', '2026-12')}
PERIODS = ('validation', 'later')
BAR = struct.Struct('<7d')


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(path, pin=None):
    require(path == path.resolve() and path.is_file() and path.is_relative_to(LAB), path.name)
    content = path.read_bytes()
    require(pin is None or digest(content) == pin, path.name + ' digest')
    return content


def pinset():
    data = json.loads(read(LAB/'protocol.json', PROTOCOL))['data']
    require(data['start'] == START and set(data['sources']) == set(UNIVERSES))
    require(data['scenarios'][:2] == [['standard', *RATES['standard']], ['stress', *RATES['higher']]])
    require(all(tuple(data['periods'][g][1:]) == MONTHS[g] for g in UNIVERSES))
    pins = {'protocol.json': PROTOCOL, 'Study.md': data['spec']}
    for file in ('rules.py', 'features.py', 'sim.py', 'tape.py'):
        pins['engine/'+file] = data['rules'][file]
    for file in pins:
        read(LAB/file, pins[file])
    for group, files in data['sources'].items():
        require(set(files) == {'json', 'bin', 'jsonl'})
        pins.update({'inputs/'+group+'.'+ext: value for ext, value in files.items()})
    return pins


def ranking_module():
    pinset()
    sys.path.insert(0, str(LAB/'engine'))
    try:
        import rules
        import tape
    finally:
        sys.path.pop(0)
    for module in [rules, tape]:
        require(Path(module.__file__).resolve() == LAB/'engine'/(module.__name__+'.py'))
    return rules


def bounds(group):
    dates = [int(datetime.fromisoformat(ym+'-01').replace(tzinfo=timezone.utc).timestamp())
             for ym in MONTHS[group]]
    return {p: (dates[k], dates[k+1]) for k, p in enumerate(PERIODS)}


class Hourly:
    def __init__(self, group, pins):
        def get(ext):
            filename = 'inputs/'+group+'.'+ext
            return read(LAB/filename, pins[filename])
        info, self.binary = json.loads(get('json')), get('bin')
        self.features = get('jsonl')
        self.group, self.names = group, info['symbols']
        self.start, self.end, self.n = info['start'], info['end'], info['hours']
        require(info['sha'] == digest(self.binary) and info['group'] == group)
        require(info['bar'] == 'open high low close quote count takerQuote')
        require(self.names == UNIVERSES[group] == sorted(self.names))
        require(self.end-self.start == self.n*H and len(self.binary) == self.n*7*BAR.size)
        require(bounds(group)['later'][1] == self.end and self.start % (24*H) == 0)
        self.sol = next(n for n in self.names if n.startswith('SOLUS'))
        self.index = {n: k for k, n in enumerate(self.names)}

    def sample(self, j, i):
        require(0 <= j < len(self.names) and 0 <= i < self.n)
        return BAR.unpack_from(self.binary, (self.n*j+i)*BAR.size)

    def bar(self, name, t):
        require(t % H == 0)
        row = self.sample(self.index[name], (t-self.start)//H)
        if row[0] <= 0:
            require(all(x == 0 for x in row), 'partial missing')
            return None
        require(0 < row[2] <= row[0] <= row[1] and all(math.isfinite(x) for x in row))
        return row[0], row[2]


def nominations(rules, names, features, mood, h):
    available = sum(x is not None for x in features)
    rising = sum(x is not None and x[2] > 0 for x in features)
    winners, ties = [], []
    for arm in range(1, 13):
        i = rules.pick(arm, features, names, mood)
        score = {}
        if available >= 4:
            for name, v in zip(names, features, strict=True):
                if v is None:
                    continue
                val = rules.score(arm, v, name[:-4] in {'BTC', 'ETH', 'BNB', 'SOL'}, rising/available, mood)
                if val is not None:
                    score[name] = val
        leader = None if i is None else names[i]
        top_names = sorted(n for n, val in score.items() if val == max(score.values()))
        require(leader == (top_names[0] if top_names else None), 'individual tie')
        winners.append(leader)
        ties.append(len(top_names) > 1)
    return [h, available, rising, mood is None, winners], ties


def prepare(source, rules):
    """Chronological decisions with audit of the existing six-hour grid and all used features."""
    lines = source.features.splitlines()
    require(len(lines) == len(range(168, source.n, 6)))
    periods = bounds(source.group)
    result, verification, daily = {}, {}, {}
    for period, (a, b) in periods.items():
        choices, sizes = [], Counter()
        missing_by_symbol = {n: 0 for n in source.names}
        tied, present = [0]*12, [0]*12
        features_checked = 0
        for t in range(a, b, 6*H):
            slot = (t-source.start)//H
            require(slot >= 168 and slot % 6 == 0)
            i, mood, vs = json.loads(lines[(slot-168)//6])
            require(i == slot and len(vs) == 7)
            require(mood is None or (type(mood) is int and 0 <= mood <= 100))
            require(daily.setdefault(t//86400, mood) == mood, 'sentiment varies within day')
            for j, vector in enumerate(vs):
                history = [source.sample(j, q) for q in range(i-168, i)]
                rebuilt = rules.row(history)
                require(vector == (None if rebuilt is None else list(rebuilt)), 'feature mismatch')
                require(vector is None or len(vector) == 15 and all(math.isfinite(v) for v in vector))
                features_checked += 1
                missing_by_symbol[source.names[j]] += vector is None
            choice, tie = nominations(rules, source.names, vs, mood, t)
            choices.append(choice)
            sizes[choice[1]] += 1
            for j in range(12):
                tied[j] += tie[j]
                present[j] += choice[4][j] is not None
        gaps = {n: sum(source.bar(n, h) is None for h in range(a, b, H)) for n in source.names}
        verification[period] = dict(hours=(b-a)//H, first=a, end=b, reviews=len(choices),
                                    population={str(k): v for k, v in sizes.items()}, missing_bars=gaps,
                                    missing_features=missing_by_symbol,
                                    missing_mood=sum(s[3] for s in choices), features_checked=features_checked,
                                    individual_ties=tied, nominations=present,
                                    fewer_than_four=sum(x[1] < 4 for x in choices))
        result[period] = choices
    return result, verification
