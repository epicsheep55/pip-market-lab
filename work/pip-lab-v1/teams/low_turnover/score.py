"""PIP-41. Single-process replay of existing local hourly archives only."""
from collections import Counter
from contextlib import ExitStack
import csv
from datetime import UTC, datetime
import hashlib
import json
from math import floor
import mmap
from struct import Struct
import sys
from freeze import HERE, LAB, digest, require, sealed, stamp, verify

START, LIMIT = 8_000_000, 620_000
PERIODS = {'majors': ('2024-08', '2025-08', '2026-02', '2026-08'),
           'solana': ('2025-01', '2025-12', '2026-06', '2026-12')}
COSTS = {'standard': (20, 3100, 1.), 'stress': (50, 6200, 1.),
         'lower': (10, 310, 1.), 'sale15': (20, 3100, .9985)}
KEY = ('group', 'window', 'rule', 'scenario', 'omitted')
PRICE = Struct('<d')
ADJACENT = ('explore', 'validation', 'later')


def epoch(month):
    return int(datetime.fromisoformat(month + '-01').replace(tzinfo=UTC).timestamp())


def windows(group):
    ends = PERIODS[group]
    return {'full': (ends[0], ends[-1]), 'matched': ('2025-02', '2026-08'),
            **dict(zip(ADJACENT, zip(ends, ends[1:])))}


class History:
    def __init__(self, group):
        stem = LAB/'inputs'/group
        info = json.loads(stem.with_suffix('.json').read_bytes())
        self.group = group
        self.symbols, self.start, self.n = info['symbols'], info['start'], info['hours']
        require(self.symbols == sorted(self.symbols) and len(self.symbols) == 7, 'membership')
        with stem.with_suffix('.bin').open('rb') as f:
            self.buf = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        require(len(self.buf) == self.n*7*56, 'tape shape')
        self.reviews = {}
        with stem.with_suffix('.jsonl').open('rb') as f:
            for z, line in enumerate(f):
                i, _, features = json.loads(line)
                require(i == 168+6*z and i < self.n and len(features) == 7, 'feature chronology')
                observed = set()
                clear = set()
                fixed, momentum = [], []
                for j, v in enumerate(features):
                    if v is None:
                        continue
                    observed.add(j)
                    _, six, day, d, w = v[:5]
                    if w <= 0 and d <= 0:
                        clear.add(j)
                    if w > 0 and d > 0:
                        fixed.append((-(w+.5*d), j))
                    if day > 0 and six > 0:
                        momentum.append((-day, j))
                self.reviews[i] = (observed, clear, tuple(j for _, j in sorted(fixed)),
                                   tuple(j for _, j in sorted(momentum)))
        require(len(self.reviews) == len(range(168, self.n, 6)), 'review coverage')

    def price(self, j, i, field=0):
        return PRICE.unpack_from(self.buf, (j*self.n+i)*56+8*field)[0]

    def mark(self, hour):
        return self.start+hour*3600

    def index(self, month):
        return (epoch(month)-self.start)//3600


def ticket(cash, fee):
    stake = min(LIMIT, (min(820_000, cash//10)-2*fee)//10000*10000)
    return stake if stake >= 420_000 else 0


def proceeds(stake, ratio, case):
    bp, fee, haircut = case
    paid = stake + fee
    received = floor(stake*((10000-bp)/10000)**2*ratio*haircut)-fee
    raw = floor(stake*ratio)-stake
    return dict(paid=paid, received=received, raw=raw, net=received-paid,
                friction=raw-(received-paid))


def concentration(net, contributions, prefix):
    # Largest positive contribution only. If none, removal leaves complete net unchanged.
    amount, name = max([(v, k) for k, v in contributions.items() if v > 0],
                       default=(0, ''))
    pool = sum(max(0, v) for v in contributions.values())
    return {prefix+'_name': name, prefix+'_amount': amount, prefix+'_positive': pool,
            prefix+'_share_positive': round(amount/pool, 9) if pool else None,
            prefix+'_share_net': round(amount/net, 9) if net and net > 0 else None,
            'without_'+prefix: net-amount if net is not None else None}


def replay(x, left, right, rule, case, omit=None):
    require(168 <= left < right <= x.n and left%6 == right%6 == 0, 'window')
    fee = case[1]
    timer = 24 if rule == 'momentum' else 96
    held, pending, first = None, None, None
    blocked = set()
    counts = Counter()
    ledger = []
    cash = peak = START
    draw = 0
    unknown = dict(unpriced_at=None, open_entry=None, open_symbol='', open_stake=None)
    # A decision at hour i precedes that hour's open and intrahour events.
    for i in range(left, right):
        if i % 6 == 0:
            counts['reviews'] += 1
            observed, clear, fixed, momentum = x.reviews[i]
            n = len(observed) - int(omit in observed)
            counts['missing_histories'] += len(x.symbols)-int(omit is not None)-n
            counts['releases'] += len(blocked & clear)
            blocked.difference_update(clear)
            ranks = momentum if rule == 'momentum' else fixed
            leader = next((j for j in ranks if j != omit), None)
            if n < 4:
                counts['no_quorum'] += 1
            elif leader is None:
                counts['no_pick'] += 1
            elif held is not None:
                counts['busy'] += 1
            elif i+1+timer >= right:
                counts['too_late'] += 1
            elif leader in blocked:
                counts['blocked'] += 1
            elif (size := ticket(cash, fee)) == 0:
                counts['too_small'] += 1
            else:
                pending = (i+1, leader, size)
        if pending and i == pending[0]:
            start, j, size = pending
            pending = None
            p = x.price(j, i)
            if p <= 0:
                counts['missed_entry'] += 1
            else:
                require(held is None and size+2*fee <= min(cash//10, 820_000), 'funding')
                held = (start, j, size, p)
                if first is None:
                    first = held
                cash -= size+fee
        if held is None:
            continue
        start, j, size, p = held
        q = x.price(j, i)
        if q <= 0:
            unknown = dict(unpriced_at=x.mark(i), open_entry=x.mark(start),
                           open_symbol=x.symbols[j], open_stake=size)
            break
        if i == start+timer:
            ratio, reason = q/p, 'time'
        elif x.price(j, i, 2) <= .85*p:
            ratio, reason = min(.85, q/p), 'stop'
            counts['stops'] += 1
            counts['worse_gaps'] += int(q < .85*p)
        else:
            continue
        row = proceeds(size, ratio, case)
        cash += row['received']
        peak = max(peak, cash)
        draw = max(draw, peak-cash)
        if rule == 'reset':
            blocked.add(j)
        ledger.append(dict(decision=x.mark(start-1), symbol=x.symbols[j], entry=x.mark(start),
                           exit=x.mark(i), reason=reason, stake=size, ratio=round(ratio, 12),
                           **row, cash=cash))
        held = None

    require(not pending and bool(held) == (unknown['unpriced_at'] is not None), 'terminal state')
    closed_net = sum(r['net'] for r in ledger)
    net = None if held else closed_net
    require(cash == START+closed_net-(held[2]+fee if held else 0), 'cash balance')
    count_names = ('reviews', 'missing_histories', 'no_quorum', 'no_pick', 'busy', 'too_late',
                   'blocked', 'releases', 'too_small', 'missed_entry', 'stops', 'worse_gaps')
    require(counts['reviews'] == sum(counts[k] for k in ('no_quorum','no_pick','busy','too_late',
            'blocked','too_small','missed_entry'))+len(ledger)+int(bool(held)), 'review accounting')
    asset, month, event = Counter(), Counter(), {}
    last = -1
    disjoint = 0
    for r in ledger:
        asset[r['symbol']] += r['net']
        month[datetime.fromtimestamp(r['exit'], UTC).strftime('%Y-%m')] += r['net']
        event[str(r['exit'])] = r['net']
        if r['decision']-168*3600 > last:
            disjoint += 1
            last = r['exit']
    result = dict(sales=len(ledger), wins=sum(r['net'] > 0 for r in ledger),
                  symbols=len(asset), disjoint=disjoint, net=net, closed_net=closed_net,
                  cash=cash, draw=draw, **unknown, **{k: counts[k] for k in count_names},
                  **{k: sum(r[k] for r in ledger) for k in ('paid','received','raw','friction')},
                  **concentration(net, event, 'sale'), **concentration(net, asset, 'asset'),
                  **concentration(net, month, 'month'))
    require(result['raw']-result['friction'] == closed_net, 'friction')
    return result, ledger, first


def hold(x, start, end, j, stake, case):
    p, q = x.price(j, start), x.price(j, end)
    missing = sum(x.price(j, k) <= 0 for k in range(start+1, end))
    ok = p > 0 and q > 0
    return dict(symbol=x.symbols[j], entry=x.mark(start), exit=x.mark(end), stake=stake,
                entry_missing=int(p <= 0), exit_missing=int(q <= 0), intermediate_missing=missing,
                net=proceeds(stake, q/p, case)['net'] if ok else None)


def compare_archive(original, result, ledger):
    keys = ('decision','symbol','entry','exit','reason','stake','ratio','net','cash')
    require([[r[k] for k in keys] for r in ledger] == original['trades'], 'control trades')
    for a, b in [('sales','n'), ('net','net'), ('closed_net','closed_net'), ('draw','draw')]:
        require(result[a] == original[b], 'control '+a)
    if original['unresolved']:
        missing = original['unresolved']
        require((result['open_symbol'],result['open_entry'],result['unpriced_at'],result['open_stake'])
                == (missing['asset'],missing['entry'],missing['unknown'],missing['size']), 'control gap')
    else:
        require(result['unpriced_at'] is None, 'unexpected gap')


def above(value, other=0):
    return None if value is None or other is None else value > other


def evaluate(group, window, paths, passive):
    cand = paths['reset','standard','']
    fixed = paths['fixed','standard','']
    momentum = paths['momentum','standard','']
    excluded = [v for (r,c,o), v in paths.items() if c == 'standard' and o]
    require(len(excluded) == 7, 'exclusion count')
    n, m = cand['net'], fixed['net']
    all_priced = all(v['net'] is not None for v in excluded)
    holds = [v['net'] for v in passive[:7]]
    sol = next(v['net'] for v in passive[:7] if v['symbol'].startswith('SOLUS'))
    first = passive[-1]['net']
    total = sum(holds) if None not in holds else None
    worst = min(v['net'] for v in excluded) if all_priced else None
    checks = dict(fewer_sales=above(fixed['sales'],cand['sales']) if None not in (n,m) else None,
                  lower_friction=above(fixed['friction'],cand['friction']) if None not in (n,m) else None,
                  at_least_100=cand['sales'] >= 100, beat_cash=above(n), beat_fixed=above(n,m),
                  beat_momentum=above(n,momentum['net']), beat_sol=above(n,sol),
                  beat_mean=above(7*n if n is not None else None,total), beat_first=above(n,first),
                  stress_positive=above(paths['reset','stress','']['net']),
                  sale15_positive=above(paths['reset','sale15','']['net']),
                  drop_best_sale=above(cand['without_sale']), drop_best_asset=above(cand['without_asset']),
                  drop_best_month=above(cand['without_month']), exclusions_positive=above(worst))
    gate = ('at_least_100','beat_cash','beat_sol','stress_positive','drop_best_sale')
    return dict(group=group, window=window, net=n, sales=cand['sales'], fixed_net=m,
                fixed_sales=fixed['sales'], momentum_net=momentum['net'], hold_sol=sol,
                mean_hold=total/7 if total is not None else None, first_hold=first,
                stress_net=paths['reset','stress','']['net'], sale15_net=paths['reset','sale15','']['net'],
                gross_change=cand['raw']-fixed['raw'] if None not in (n,m) else None,
                friction_saved=fixed['friction']-cand['friction'] if None not in (n,m) else None,
                worst_exclusion=worst, unpriced_exclusions=sum(v['net'] is None for v in excluded),
                positive_exclusions=sum(above(v['net']) is True for v in excluded),
                **checks, failures='|'.join(k for k,v in checks.items() if v is False),
                undefined='|'.join(k for k,v in checks.items() if v is None),
                passes=all(checks.values()),
                original_gate=all(checks[k] for k in gate) if window in ('validation','later') else None)


class Table:
    """Write new evidence once. A rerun hashes the regenerated stream in memory."""
    def __init__(self, name, stack):
        self.path = HERE/name
        self.output = None if self.path.exists() else stack.enter_context(self.path.open('xb'))
        self.hash = hashlib.sha256()
        self.writer = None
        self.rows = 0

    def write(self, line):
        blob = line.encode('ascii')
        self.hash.update(blob)
        if self.output:
            self.output.write(blob)
        return len(line)

    def add(self, row):
        if self.writer is None:
            self.writer = csv.DictWriter(self, fieldnames=tuple(row), lineterminator='\n')
            self.writer.writeheader()
        require(tuple(row) == self.writer.fieldnames, 'table layout')
        self.writer.writerow(row)
        self.rows += 1

    def receipt(self):
        value = self.hash.hexdigest()
        require(digest(self.path) == value, 'difference: '+self.path.name)
        return dict(rows=self.rows, sha256=value)


def main():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    lock = sealed()
    begin = stamp()
    archive = {}
    for arm, label in ((1,'momentum'),(10,'fixed')):
        books = json.loads((LAB/f'run01/arm-{arm:02d}.json').read_bytes())['books']
        for group, data in books.items():
            for r in data['outcomes']:
                archive[group,r['phase'],label,r['scenario']] = r
    checked = checked_rows = 0
    with ExitStack() as stack:
        out = {name: Table(name+'.csv', stack) for name in ('cases','trades','passive','comparisons')}
        for group in PERIODS:
            x = History(group)
            try:
                for window, (start, end) in windows(group).items():
                    a, b = x.index(start), x.index(end)
                    paths = {}
                    for scenario, case in COSTS.items():
                        holds = [hold(x,a+1,b-1,j,LIMIT,case) for j in range(7)]
                        for rule, omit in [('fixed',None),('momentum',None),('reset',None)]+[
                                ('reset',j) for j in range(7)]:
                            omitted = '' if omit is None else x.symbols[omit]
                            key = dict(zip(KEY, (group,window,rule,scenario,omitted)))
                            result, ledger, first = replay(x,a,b,rule,case,omit)
                            paths[rule,scenario,omitted] = result
                            if (group,window,rule,scenario) in archive:
                                compare_archive(archive[group,window,rule,scenario],result,ledger)
                                checked += 1
                                checked_rows += len(ledger)
                            if rule == 'reset' and omit is None:
                                if first:
                                    i, j, size, _ = first
                                    holds.append(hold(x,i,b-1,j,size,case))
                                else:
                                    holds.append(dict.fromkeys(holds[0]))
                            out['cases'].add(dict(**key,start=start,end=end,**result))
                            for row in ledger:
                                out['trades'].add(dict(**key,**row))
                        for idx, ref in enumerate(holds):
                            out['passive'].add(dict(group=group,window=window,scenario=scenario,
                                            reference='first' if idx == 7 else 'single',**ref))
                        if scenario == 'standard':
                            passive = holds
                    out['comparisons'].add(evaluate(group, window, paths, passive))
            finally:
                x.buf.close()
    require(checked == len(archive) == 36, 'archived controls')
    proof = dict(source_seal=lock, controls=checked, control_rows=checked_rows,
                 files={t.path.name: t.receipt() for t in out.values()})
    require(sealed() == lock, 'inputs changed during replay')
    verify('receipt.json', proof, create=True)
    print(begin, stamp(), proof)


if __name__ == '__main__':
    main()
