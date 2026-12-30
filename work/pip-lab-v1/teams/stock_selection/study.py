"""PIP-246. Local historical research. Use Python 3.12 -B -I -S."""
import csv
import datetime as dt
import hashlib
import importlib.util
import io
import itertools
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB / 'multi_asset'
LOCK = HERE / 'Seal.json'
OUT = HERE / 'results'
ORIGINAL = {
    'Lock.json': 'c3810abb8d0ad46a6abb8193e8edc2527f8957100e0d327be19ff9678b564475',
    'results/Evidence.json': 'aa5902b04f481692fed36fed29f1634655ba014902cc0dcde081d7e490d3723e',
    'Checked.json': '2a4cb818e78083c9eb3a9cc8b059ecc83c9dfd55b1dbff9eaf7d6f58bbac4a87'
}
NAMES = ('COST', 'GOOGL', 'JNJ', 'JPM', 'KO', 'NVDA', 'WMT', 'XOM')
PAIRS = tuple('+'.join(pair) for pair in itertools.combinations(NAMES, 2))
NAMED = 'GOOGL+NVDA'
REMOVE = {'no_nvda': {'NVDA'}, 'no_googl': {'GOOGL'}, 'no_both': {'GOOGL', 'NVDA'}}
REFERENCE = {'spy': 'spy', 'qqq': 'qqq', 'fixed_ai': NAMED, 'blend': 'blend', 'cash': 'cash'}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    require(path.resolve() == path, f'path redirected {path.name}')
    return path.read_bytes()


def freeze(path, data):
    require(path.resolve() == path and path.is_relative_to(HERE), 'bad destination')
    if not path.exists():
        with path.open('xb') as out:
            out.write(data)
    require(read(path) == data, f'replay differs {path.name}')
    return sha(data)


def pack(obj):
    return json.dumps(obj, sort_keys=True, indent=2, allow_nan=False).encode() + b'\n'


def csv_bytes(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('ascii')


def check_original():
    for name, expected in ORIGINAL.items():
        require(sha(read(SOURCE / name)) == expected, f'reference {name}')
    source_files = json.loads(read(SOURCE / 'Lock.json'))['files']
    receipt = json.loads(read(SOURCE / 'results/Evidence.json'))
    checked = json.loads(read(SOURCE / 'Checked.json'))
    require(len(source_files) == 15 and receipt['frozen'] == ORIGINAL['Lock.json'], 'origin')
    require(not checked['unequal'] and checked['evidence'] == ORIGINAL['results/Evidence.json'], 'review')
    for name, digest in source_files.items():
        require(sha(read(LAB / name)) == digest, f'original changed {name}')
    for name, digest in receipt['digests'].items():
        require(sha(read(SOURCE / 'results' / name)) == digest, f'output changed {name}')
    return {name: sha(read(HERE / name)) for name in ('Plan.md', 'study.py')} | ORIGINAL


def load_engine():
    spec = importlib.util.spec_from_file_location('sealed_reference', SOURCE / 'engine.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def company_weight(picks, spy=0.8):
    require(len(picks) <= 2, 'more than two direct names')
    return ({'SPY': spy} if spy else {}) | {s: 0.10 for s in picks}


def even(pool):
    return {'SPY': .8} | {s: .2 / len(pool) for s in pool}


def prior(spans, pool, m=1, mode='full', start=0):
    """Recompute each anniversary using a strict price prefix, even for midyear fresh starts."""
    targets, records = [], []
    for k in range(13 + start, len(spans)):
        month = spans[k][0][0][:7]
        effective = k - ((int(month[5:]) - m) % 12)
        require(effective >= 13, 'missing earlier annual decision')
        first_day, first = spans[effective - 13][-1]
        signal_day, last = spans[effective - 1][-1]
        change = spans[effective][0][0]
        require(first_day < signal_day < change <= spans[k][0][0], 'late signal')
        require(int(change[5:7]) == m, 'wrong anniversary')
        require(int(signal_day[:4]) - int(first_day[:4]) == 1 and signal_day[5:7] == first_day[5:7], 'horizon')
        strength = {s: last[s] / first[s] for s in pool}
        threshold = last['SPY'] / first['SPY']
        chosen = sorted(pool, key=lambda s: (-strength[s], s))[:2]
        keep = chosen if mode in ('full', 'cash80') else [s for s in chosen if strength[s] > threshold]
        spy = {'full': .80, 'cash80': 0., 'cash_filter': .80, 'spy_filter': 1 - len(keep) * .1}[mode]
        targets.append(company_weight(keep, spy))
        if k == 13 + start or k == effective:
            records.append(dict(first=first_day, signal=signal_day, effective=change,
                                first_used=spans[k][0][0], top=chosen[0], second=chosen[1],
                                direct='+'.join(keep), spy=spy))
    return targets, records


def candidates(spans, ref):
    plans = {name: ref[name] for name in ('cash', 'spy', 'qqq', 'blend')}
    traces = []

    def add_prior(key, pool, month=1, mode='full', start=0):
        path, records = prior(spans, pool, month, mode, start)
        traces.extend(dict(key=key, **row) for row in records)
        plans[key] = [None] * start + path

    for pair in PAIRS:
        plans[pair] = [company_weight(pair.split('+'))] * 126
    plans['equal'] = [even(NAMES)] * 126
    add_prior('prior', NAMES)
    for variant in ('cash_filter', 'spy_filter', 'cash80'):
        add_prior('prior_' + variant, NAMES, mode=variant)
    for removal, omitted in REMOVE.items():
        members = tuple(s for s in NAMES if s not in omitted)
        keep = [s for s in NAMED.split('+') if s not in omitted]
        plans['equal_' + removal] = [even(members)] * 126
        add_prior('prior_' + removal, members)
        plans['cash_' + removal] = [company_weight(keep, .8)] * 126
        plans['spy_' + removal] = [company_weight(keep, 1 - len(keep) * .1)] * 126
    for month in range(1, 13):
        add_prior(f'shift_{month:02d}', NAMES, month=month, start=12)
    require(len(PAIRS) == 28 and len(plans) == 61, 'scope')
    require(plans[NAMED] == ref['fixed_ai'] and plans['spy_no_both'] == ref['spy'], 'control identity')
    require(plans['shift_01'][12:] == plans['prior'][12:], 'aligned January shifts')
    for key, path in plans.items():
        require(len(path) == 126, 'wrong targets')
        for k, row in enumerate(path):
            if row is None:
                require(k < 12 and key.startswith('shift_'), 'missing target')
                continue
            require(math.fsum(row.values()) <= 1 + 1e-12 and all(v > 0 for v in row.values()), 'budget')
            require(max(row.get(s, 0.) for s in NAMES) < .1000001, 'stock limit')
    return plans, traces


def add_ticket_audit(engine):
    # Keep the sealed trading math. Observe rebalance exclusions and capital scaling only.
    class Audited(engine.Balance):
        def __init__(self, cost, mode):
            super().__init__(cost, mode)
            self.small_sales = self.small_buys = self.no_cash = self.scaled = 0

        def sell(self, p, w):
            total = self.cash + self.mark(p)
            for s, units in self.positions.items():
                target = total * w.get(s, 0.)
                if target > engine.EPS and engine.EPS < units * p[s] - target < 25.:
                    self.small_sales += 1
            return super().sell(p, w)

        def buy(self, p, w):
            total = self.cash + self.mark(p)
            gap = [total * v - self.positions.get(s, 0.) * p[s] for s, v in w.items()]
            self.small_buys += sum(engine.EPS < v < 25 for v in gap)
            requested = [v for v in gap if v >= 25]
            funds = self.cash - len(requested) * self.flat
            previous = self.buys
            super().buy(p, w)
            if funds <= 0:
                self.no_cash += len(requested)
                require(self.buys == previous, 'unfunded ticket')
            else:
                require(self.buys - previous == len(requested), 'missing purchase')
                if funds < math.fsum(requested) * (1 + self.rate) - engine.EPS:
                    self.scaled += len(requested)
    return Audited


def validate_original(rows, months):
    existing = {(r['strategy'], r['cost'], r['mode'], r['start'], r['months']): r for r in rows}
    ledgers = {(r['strategy'], r['cost'], r['mode'], r['month']): r for r in months}
    counts = {}
    for file, expected in [('Accounts', 30), ('Starts', 1725), ('Months', 3780)]:
        n = 0
        for row in csv.DictReader(io.StringIO(read(SOURCE / f'results/{file}.csv').decode('ascii'))):
            if row['strategy'] not in REFERENCE or (file == 'Starts' and row['mode'] != 'retain'):
                continue
            rule = REFERENCE[row['strategy']]
            index = rule, row['cost'], row['mode']
            if file == 'Months':
                scored = ledgers[index + (row['month'],)]
            else:
                scored = existing[index + (row['start'], int(row['months']))]
            for field, v in row.items():
                if field != 'strategy':
                    require(str(scored[field]) == v, f'original mismatch {file}/{field}')
            n += 1
        require(n == expected, f'{file} control count {n}')
        counts[file] = n
    return counts


def score(pin):
    require(pin == sha(read(LOCK)) and json.loads(read(LOCK))['files'] == check_original(), 'different study')
    engine = load_engine()
    months, spans, symbols = engine.price_history()
    clocks = spans[13:]
    require(months[13] == '2016-01' and months[-1] == '2026-06', 'calendar')
    ref = engine.signals(spans)
    plans, traces = candidates(spans, ref)
    names = [r for r in plans if not r.startswith('shift_')]
    audit = add_ticket_audit(engine)
    accounts, monthly, tickets, shifts, weights = [], [], [], [], []
    for key, path in plans.items():
        for m, target in zip(months[13:], path, strict=True):
            if target is not None:
                weights.append(dict(key=key, month=m, cash=max(0., 1. - math.fsum(target.values())),
                                    **{s: target.get(s, 0.) for s in symbols}))
        for cost in engine.COST:
            if key.startswith('shift_') or key in ['spy', 'qqq', 'blend', 'equal', NAMED]:
                shifts.append(engine.run(clocks, plans, key, cost, 'retain', 12, 114)[0])
            if key not in names:
                continue
            for mode in ('retain', 'pay'):
                account, ledger = engine.run(clocks, plans, key, cost, mode, 0, 126)
                accounts.append(account)
                monthly.extend(ledger)
                check = audit(cost, mode)
                for k, block in enumerate(clocks):
                    event = check.run_month(block, path[k], k == 125)
                    require(all(event[f] == ledger[k][f] for f in event), 'audit reconciliation')
                tickets.append(dict(strategy=key, cost=cost, mode=mode, skipped_small_sales=check.small_sales,
                                    skipped_small_buys=check.small_buys, no_funding=check.no_cash,
                                    scaled=check.scaled, missing_prices=0))
            for start, length in [(0, 60), (60, 66)] + [(first, 12) for first in range(115)]:
                accounts.append(engine.run(clocks, plans, key, cost, 'retain', start, length)[0])
    require(len(accounts) == len(names) * 3 * 119 and len(monthly) == len(names) * 3 * 2 * 126, 'path scope')
    require(len(shifts) == 17 * 3 and all(r['months'] == 114 for r in shifts), 'calendar shifts')
    reference = validate_original(accounts, monthly)
    require(json.loads(read(LOCK))['files'] == check_original(), 'study drift')
    OUT.mkdir(exist_ok=True)
    data = dict(Accounts=accounts, Months=monthly, Calendar=shifts, TicketAudit=tickets, Signals=traces, Weights=weights)
    receipt = dict(seal=pin, control_records=reference, counts={name: len(values) for name, values in data.items()},
                   daily_sessions=sum(map(len, clocks)), first=clocks[0][0][0], last=clocks[-1][-1][0], unpriced=0,
                   files={name: freeze(OUT / (name + '.csv'), csv_bytes(values)) for name, values in data.items()})
    print('evidence', freeze(OUT / 'Evidence.json', pack(receipt)), receipt['counts'], flush=True)


if __name__ == '__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12),
            'Use Python 3.12 -B -I -S')
    if sys.argv[1:] == ['seal']:
        require(not LOCK.exists() and not OUT.exists(), 'already sealed')
        print('sealed', freeze(LOCK, pack(dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(), files=check_original()))))
    elif len(sys.argv) == 3 and sys.argv[1] == 'score':
        score(sys.argv[2])
    else:
        raise SystemExit('require seal or score with seal digest')
