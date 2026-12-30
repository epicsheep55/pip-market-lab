"""PIP-161. Offline BTC controls. Money in microdollars, prices in 1e-8 USDT."""
import csv
import hashlib
import io
import json
import statistics
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


HOME = Path(__file__).resolve().parent
SOURCE = HOME.parents[1] / 'vibe_cross'
RELEASE = 'b243fd2109d660f588b629d6d55adffc9fc470bf5c14dc1ed075ce1df314d024'
FREEZE = '9ec7d6df568ec5338e79d04d8c78d505faa6524e9297ad7feb755df2ab6844fc'
BASE = HOME.parent / 'common_clock' / 'Trades.csv'
OPENING = 8_000_000
STAKE = 620_000
CAP = 820_000
FEES = {'standard': (20, 3100), 'stress': (50, 6200)}
FIRST = date(2024, 1, 1)
LAST = date(2026, 11, 30)
N = (LAST - FIRST).days + 1


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def price(raw):
    value = Decimal(raw) * 10**8
    check(value.is_finite() and value > 0 and value == int(value), 'invalid price')
    return int(value)


@dataclass(frozen=True)
class Bar:
    opening: int
    high: int
    low: int
    close: int


def read_prices():
    check(digest(HOME.parent / 'Freeze.json') == FREEZE, 'protocol receipt changed')
    freeze = json.loads((HOME.parent / 'Freeze.json').read_text(encoding='utf-8'))
    check(digest(HOME.parent / 'Plan.md') == freeze['plan_sha256'], 'protocol changed')
    for name, expected in freeze['PIP-153'].items():
        check(digest(SOURCE / name) == expected, f'changed input {name}')
    check(digest(SOURCE / 'Release.json') == RELEASE, 'release changed')
    release = json.loads((SOURCE / 'Release.json').read_text(encoding='utf-8'))
    for name in ['Daily.csv', 'Prices.csv', 'Trades.csv', 'Summary.json']:
        check(digest(SOURCE / name) == release['files'][name], f'release mismatch {name}')
    raw = rows(SOURCE / 'Prices.csv')
    check(len(raw) == 61 + N == 1126, 'incomplete prices')
    prices = []
    for i, r in enumerate(raw):
        check(date.fromisoformat(r['date']) == FIRST + timedelta(days=i - 61), 'calendar break')
        bar = Bar(*(price(r[k]) for k in ['open', 'high', 'low', 'close']))
        check(bar.low <= bar.opening <= bar.high and bar.low <= bar.close <= bar.high, 'bad OHLC')
        prices.append(bar)
    return prices[61:]


def affordable(cash, fixed):
    return STAKE + 2 * fixed <= min(CAP, cash // 10)


def net_profit(entry, exit_price, bp, fixed):
    numerator = STAKE * exit_price * (10_000 - bp)**2
    return numerator // (entry * 10_000**2) - STAKE - 2 * fixed


def as_date(index):
    return (FIRST + timedelta(days=index)).isoformat()


def as_index(text):
    result = (date.fromisoformat(text) - FIRST).days
    check(0 <= result < N, 'trade outside score period')
    return result


@dataclass(frozen=True, order=True)
class Slot:
    start: int
    end: int
    phase: str
    original_id: int

    @property
    def length(self):
        return self.end - self.start + 1


def validate_slots(slots, n):
    last = -1
    for s in slots:
        check(last < s.start <= s.end < n, 'overlap or invalid slot')
        check(s.phase in {'open', 'day', 'close'}, 'unrecognized exit phase')
        check(s.start != s.end or s.phase != 'open', 'entry and exit at same open')
        last = s.end


def settle(slot, prices, stops=True):
    """Returns day number, execution type and price in hundredths of 1e-8 USDT."""
    if not stops:
        bar = prices[slot.end]
        if slot.phase == 'open':
            return slot.end, 'scheduled_open', 100 * bar.opening
        return slot.end, 'scheduled_close', 100 * bar.close
    threshold = 85 * prices[slot.start].opening
    for day in range(slot.start, slot.end + 1):
        bar = prices[day]
        opening = 100 * bar.opening
        if day > slot.start and opening <= threshold:
            return day, 'gap' if opening < threshold else 'stop_open', opening
        if day == slot.end and slot.phase == 'open':
            return day, 'scheduled_open', opening
        if 100 * bar.low <= threshold:
            return day, 'stop_day', threshold
        if day == slot.end:
            return day, 'scheduled_close', 100 * bar.close
    raise ValueError('sale not priced')


def read_schedule():
    trades = rows(BASE)
    original = {case: [r for r in trades if r['case'] == case and r['rule'] == 'sma']
                for case in FEES}
    slots = []
    for idx, r in enumerate(original['standard'], 1):
        check(r['reason'] in {'cross', 'gap', 'stop', 'end'}, 'unsupported sale reason')
        phase = 'open' if r['reason'] in {'cross', 'gap'} else 'close'
        slot = Slot(as_index(r['entry_date']), as_index(r['exit_date']), phase, idx)
        check(slot.length == int(r['exposed_days']), 'original exposure mismatch')
        slots.append(slot)
    check(len(slots) > 0, 'no realized intervals')
    validate_slots(slots, N)
    return slots, original


def shift(slots, offset, n):
    """Move all lots together. Reject an interval crossing the date seam."""
    shifted = []
    for s in slots:
        start = (s.start + offset) % n
        end = start + s.length - 1
        if end >= n:
            return None
        shifted.append(Slot(start, end, s.phase, s.original_id))
    shifted.sort()
    validate_slots(shifted, n)
    return shifted


def score(prices, slots, case, mode, offset, occupied, cash=OPENING):
    bp, fixed = FEES[case]
    account = cash
    reasons = Counter()
    covered = set()
    denials = 0
    truncated = 0
    below_sale = 0
    attempts = []
    for s in slots:
        attempt = dict(case=case, mode=mode, offset=offset, lot=s.original_id,
                       start=as_date(s.start), planned_end=as_date(s.end),
                       scheduled_phase=s.phase, cash_before=account)
        attempts.append(attempt)
        if not affordable(account, fixed):
            denials += 1
            attempt.update(reason='denied', cash_after=account)
            continue
        entry = 100 * prices[s.start].opening
        day, kind, sale = settle(s, prices, stops=(mode == 'stopped'))
        check(s.start <= day <= s.end, 'sale outside schedule')
        actual_days = set(range(s.start, day + 1))
        check(covered.isdisjoint(actual_days), 'overlapping executed lots')
        covered.update(actual_days)
        net = net_profit(entry, sale, bp, fixed)
        gross = STAKE * sale // entry
        below_sale += gross < 5_000_000
        reasons[kind] += 1
        truncated += day < s.end
        account += net
        attempt.update(actual_end=as_date(day), reason=kind, entry_1e10=entry, sale_1e10=sale,
                       gross_sale=gross, expenses=gross - STAKE - net, net=net, cash_after=account)
    path = dict(case=case, mode=mode, offset=offset, status='included' if offset else 'baseline',
                net=account-cash, planned_days=sum(s.length for s in slots),
                realized_days=len(covered), truncations=truncated, denied=denials,
                missing_entries=0, missing_exits=0, closed=sum(reasons.values()),
                gaps=reasons['gap'], stop_open=reasons['stop_open'], stop_day=reasons['stop_day'],
                scheduled_open=reasons['scheduled_open'], scheduled_close=reasons['scheduled_close'],
                overlap_days=len(covered & occupied), below_min_buy=sum(reasons.values()),
                below_min_sale=below_sale)
    check(path['closed'] + path['denied'] == len(slots), 'unexplained missing trades')
    return path, attempts


def verify_baseline(attempts, original):
    expected_reason = {'cross': 'scheduled_open', 'gap': 'gap', 'end': 'scheduled_close'}
    check(len(attempts) == len(original), 'shift zero count changed')
    for a, r in zip(attempts, original, strict=True):
        kind = expected_reason.get(r['reason'], 'stop_' + r['exit_phase'])
        check(a['start'] == r['entry_date'] and a['actual_end'] == r['exit_date'], 'date mismatch')
        check(a['reason'] == kind, 'exit mechanism mismatch')
        check(a['net'] == int(r['net']) and a['cash_after'] == int(r['balance_after']), 'cash mismatch')
        check(a['entry_1e10'] == Decimal(r['entry_price']) * 10**10, 'entry price mismatch')
        check(a['sale_1e10'] == Decimal(r['exit_price']) * 10**10, 'sale price mismatch')


def metrics(rows):
    return {'min': min(rows), 'median': statistics.median(rows), 'max': max(rows)}


def summarize(paths):
    baseline = paths[0]
    valid = [p for p in paths if p['status'] == 'included']
    seam = sum(p['status'] == 'seam' for p in paths)
    check(len(valid) + seam == N - 1, 'missing shifts')
    check(seam == baseline['planned_days'] - baseline['closed'] - baseline['denied'],
          'unexpected seam rejection count')
    nets = [p['net'] for p in valid]
    ties = nets.count(baseline['net'])
    exceed = sum(n > baseline['net'] for n in nets)
    return dict(case=baseline['case'], mode=baseline['mode'], baseline=baseline,
                included=len(valid), rejected_seam=seam, net=metrics(nets),
                strictly_lower=len(valid) - exceed - ties, ties=ties, strictly_higher=exceed,
                at_least=exceed+ties, fraction_at_least=(exceed+ties)/len(valid),
                profitable_shifts=sum(n > 0 for n in nets),
                realized_days=metrics([p['realized_days'] for p in valid]),
                overlap_days=metrics([p['overlap_days'] for p in valid]),
                offsets_with_truncations=sum(bool(p['truncations']) for p in valid),
                totals={k: sum(p[k] for p in valid) for k in
                        ('truncations', 'gaps', 'stop_open', 'stop_day', 'denied',
                         'missing_entries', 'missing_exits', 'closed', 'below_min_buy', 'below_min_sale')})


def csv_bytes(records):
    fields = list(dict.fromkeys(k for row in records for k in row))
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fields, lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue().encode('utf-8')


def json_bytes(data):
    return (json.dumps(data, indent=2) + '\n').encode('utf-8')


def produce():
    check(sys.version_info[:2] == (3, 12), 'Python 3.12 required')
    prices = read_prices()
    slots, originals = read_schedule()
    occupied = {i for s in slots for i in range(s.start, s.end + 1)}
    placements, attempts, results = [], [], []
    for case in FEES:
        for mode in ['stopped', 'duration']:
            paths = []
            for offset in range(N):
                shifted = shift(slots, offset, N)
                if shifted is None:
                    paths.append(dict(case=case, mode=mode, offset=offset, status='seam'))
                    continue
                path, lots = score(prices, shifted, case, mode, offset, occupied)
                if mode == 'stopped' and offset == 0:
                    verify_baseline(lots, originals[case])
                if mode == 'duration' and path['denied'] == 0:
                    check(path['realized_days'] == len(occupied), 'duration mismatch')
                paths.append(path)
                attempts.extend(lots)
            placements.extend(paths)
            results.append(summarize(paths))
    data = dict(unit='microdollars at USDT parity', days=N, warmup=61, absent_bars=0,
                invalid_bars=0, nonzero_offsets=N-1, original_intervals=len(slots),
                planned_days=len(occupied), original_overlaps=0, shifted_overlaps_within_account=0,
                results=results)
    files = {'Placements.csv': csv_bytes(placements), 'Attempts.csv': csv_bytes(attempts),
             'Summary.json': json_bytes(data)}
    receipt = dict(run='PIP-161', plan_receipt=FREEZE, source_release=RELEASE,
                   python=sys.version.split()[0], common_clock_trades=digest(BASE),
                   code={name: digest(HOME / name) for name in ['controls.py', 'test_controls.py']},
                   files={name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
                   placement_rows=len(placements), attempt_rows=len(attempts),
                   verified_stopped_baseline_lots=sum(len(x) for x in originals.values()))
    files['Receipt.json'] = json_bytes(receipt)
    return files


if __name__ == '__main__':
    check(len(sys.argv) == 2 and sys.argv[1] in {'write', 'check'}, 'use write or check')
    outputs = produce()
    for filename, content in outputs.items():
        path = HOME / filename
        if sys.argv[1] == 'write' and not path.exists():
            path.write_bytes(content)
        check(path.read_bytes() == content, f'{filename} changed')
    print(outputs['Receipt.json'].decode('utf-8'))
