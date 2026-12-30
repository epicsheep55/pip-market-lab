"""Offline reconstruction of paper choices. No imports of the original engine."""
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from itertools import combinations
import json
from math import floor
from pathlib import Path
from struct import unpack_from
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PIN = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
SPEC = '21bef442ff2a3acbc7fa88d28cbeb7ab1e452c8ee97cac9f49817c5b093f0c6e'
IDS = range(1, 13)
SLOT = 6 * 3600


def check(test, reason):
    if not test:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def read(rel, pin):
    path = LAB / rel
    check(path == path.resolve() and path.is_file(), 'input path')
    raw = path.read_bytes()
    check(digest(raw) == pin, f'changed file {rel}')
    return raw


def ts(month):
    return int(datetime.fromisoformat(month + '-01T00:00:00+00:00').timestamp())


def choose(symbols, mood, rows):
    """Enumerate each eligible symbol once. Ties retain the alphabetically first."""
    available = [(symbol, f) for symbol, f in zip(symbols, rows, strict=True) if f]
    picks = {}
    if len(available) < 4:
        return picks
    rising = sum(f[2] > 0 for _, f in available) / len(available)
    leaders = {}

    def candidate(arm, value):
        if arm not in leaders or value > leaders[arm]:
            picks[arm] = symbol
            leaders[arm] = value

    for symbol, f in available:
        one, six, day, three, week, high, vol, taker, noise, rsi, _, z, ma, prev, _ = f
        if day > 0 and six > 0:
            candidate(1, day)
        if week > 0 and six < -0.015 and one > 0:
            candidate(2, -six)
        if high > 0 and vol > 1.25:
            candidate(3, high)
        if six > 0 and vol >= 1.2 and taker > .54:
            candidate(4, taker)
        if symbol[:-4] in ('BNB', 'BTC', 'ETH', 'SOL') and day >= 0 and week > 0:
            candidate(5, week)
        if vol >= 2 and .005 < six < .1:
            candidate(6, vol)
        if .5 < rsi < .8 and prev <= 0 < ma:
            candidate(7, ma)
        if mood is not None and mood <= 35 and one > 0 > day:
            candidate(8, -day)
        if z <= -1.75 and rsi < .4:
            candidate(9, -z)
        if week > 0 and three > 0:
            candidate(10, week + three / 2)
        # Recompute both branches directly, without copying either other pick.
        if rising >= .6 and min(day, six) > 0:
            candidate(11, day)
        if rising <= .4 and z < -1.75 and rsi < .4:
            candidate(11, -z)
        if high > 0 and noise < .004 and vol > 1.5 and taker > .5:
            candidate(12, high / (noise + .0001))
    return picks


def summarize(keys):
    counts = Counter(item for series in keys.values() for item in series)
    total = sum(counts.values())
    return {
        'rows': total, 'distinct': len(counts), 'excess': total - len(counts),
        'repeated_keys': sum(v > 1 for v in counts.values()),
        'max_multiplicity': max(counts.values(), default=0),
        'multiplicity_histogram': dict(sorted(Counter(counts.values()).items())),
    }


def pairs(keys):
    result = []
    times = {i: {k[0] for k in s} for i, s in keys.items()}
    for i, j in combinations(sorted(keys), 2):
        x, y = keys[i], keys[j]
        both = len(times[i] & times[j])
        shared = len(x & y)
        union = len(x | y)
        result.append(dict(i=i, j=j, simultaneous=both, same_instrument=shared,
                           union=union, jaccard=round(shared / union, 6) if union else None))
    return result


def adaptive(keys):
    target, momentum, reverse = keys[11], keys[1], keys[9]
    missed = sorted(target - momentum - reverse)
    example = None
    if missed:
        t, symbol = missed[0]
        example = [datetime.fromtimestamp(t, UTC).isoformat(), symbol]
    return dict(count=len(target), matched=len(target) - len(missed),
                unmatched=len(missed), first_unmatched=example,
                also_momentum=len(target & momentum), also_reversion=len(target & reverse),
                also_both=len(target & momentum & reverse))


def shifts(keys, start, end):
    out = []
    for weeks in range(1, 5):
        moved = {(start + (t - start + weeks * 28 * SLOT) % (end - start), s)
                 for t, s in keys[11]}
        check(len(moved) == len(keys[11]), 'shift collision')
        matches = len(moved & (keys[1] | keys[9]))
        out.append(dict(weeks=weeks, matched=matches, count=len(moved)))
    return out


def reconcile(ledger, picks, left, right, duration, quote):
    """Use observed sales to check each reconstructed signal's disposition."""
    audit = Counter()
    trades = iter(ledger['trades'])
    cash, busy = 8_000_000, -1
    opened, paths = set(), set()
    missing = ledger['unresolved']
    unresolved = False
    for t in range(left, right, SLOT):
        audit['reviews'] += 1
        if t not in picks:
            continue
        symbol = picks[t]
        audit['signals'] += 1
        entry = t + 3600
        horizon = entry + duration * 3600
        ticket = min(620_000, ((min(820_000, cash // 10) - 6200) // 10_000) * 10_000)
        if busy >= t:
            audit['overlap'] += 1
        elif horizon >= right:
            audit['window_end'] += 1
        elif ticket < 420_000:
            audit['too_small'] += 1
        elif missing and missing['decision'] == t:
            check((symbol, entry, ticket) == (missing['asset'], missing['entry'], missing['size'])
                  and entry < missing['unknown'] <= horizon and quote(entry, symbol) > 0
                  and quote(missing['unknown'], symbol) <= 0, 'missing position')
            opened.add((t, symbol))
            audit['unpriced'] += 1
            unresolved = True
            break
        else:
            # Guard against inventing a fill when an entry hour is missing.
            if quote(entry, symbol) <= 0:
                audit['no_entry'] += 1
                continue
            d, s, e, close, reason, stake, ratio, pnl, after = next(trades)
            check((d, s, e, stake) == (t, symbol, entry, ticket), 'open mismatch')
            check((reason == 'time' and close == horizon) or
                  (reason == 'stop' and entry <= close < horizon), 'sale time')
            check(cash + pnl == after, 'cash mismatch')
            est = floor(ticket * .998 ** 2 * ratio) - ticket - 6200
            check(abs(est - pnl) <= 1, 'cash outside rounded ratio tolerance')
            opened.add((t, symbol))
            paths.add((d, s, e, close, reason, stake, pnl))
            audit[reason] += 1
            cash, busy = after, close
    check(next(trades, None) is None and len(paths) == ledger['n'], 'omitted sale')
    check(bool(missing) == unresolved and dict(audit) == ledger['audit'], 'audit mismatch')
    check(cash - 8_000_000 == ledger['closed_net'] and
          ledger['net'] == (None if missing else cash - 8_000_000), 'ledger net')
    return opened, paths, audit


def study(group, phase, a, b, choices, books, plan, quote):
    start, end = ts(a), ts(b)
    grid = range(start, end, SLOT)
    raw = {i: {(t, choices[t][i]) for t in grid if i in choices[t]} for i in IDS}
    openings, exits, audits = {}, {}, {}
    for i in IDS:
        found = [x for x in books[i][group]['outcomes'] if x['scenario'] == 'standard'
                 and x['phase'] == phase]
        check(len(found) == 1, 'ambiguous ledger')
        row = found[0]
        check((row['start'], row['end'], row['bps'], row['fee'], row['id'], row['group'])
              == (a, b, 20, 3100, i, group), 'standard stratum')
        opened, paths, audit = reconcile(row, dict(raw[i]), start, end,
                                         plan['hours'][i-1], quote)
        openings[i] = opened
        exits[i] = paths
        audits[i] = dict(
            complete=row['unresolved'] is None, full_calendar_signals=len(raw[i]),
            recorded_signals=audit['signals'], recorded_reviews=audit['reviews'],
            scheduled_after_halt=len(grid) - audit['reviews'], recorded_opens=len(opened),
            settled_sales=len(paths), net_microdollars=row['net'],
            settled_change_microdollars=row['closed_net'],
        )
    checks = dict(
        incomplete_ledgers=sum(not x['complete'] for x in audits.values()),
        post_halt_signal_rows=sum(x['full_calendar_signals'] - x['recorded_signals']
                                  for x in audits.values()),
        post_halt_scheduled_rows=sum(x['scheduled_after_halt'] for x in audits.values()),
    )
    check(sum(map(len, openings.values())) - sum(map(len, exits.values())) ==
          checks['incomplete_ledgers'], 'missing not counted')
    return dict(
        basket=group, phase=phase, from_utc=a, until_exclusive_utc=b,
        six_hour_rows=len(grid), missing=checks, ledger_audit=audits,
        signal_keys=summarize(raw), open_keys=summarize(openings), sale_paths=summarize(exits),
        adaptive_choices=adaptive(raw), adaptive_opens=adaptive(openings),
        adaptive_sale_paths=adaptive_path_counts(exits),
        cyclic_control=shifts(raw, start, end), signal_pairs=pairs(raw), open_pairs=pairs(openings),
    )


def adaptive_path_counts(exits):
    x = exits[11]
    return {'count': len(x), 'matched': len(x & (exits[1] | exits[9]))}


def synthetic():
    single = {1: {(0, 'A'), (SLOT, 'B')}}
    duplicate = {**single, 2: set(single[1])}
    divergent = {1: {(0, 'A')}, 2: {(0, 'B')}}
    empty = {1: set(), 2: set()}
    fixture = {
        'duplicated_strategy_unique_keys_unchanged': summarize(single)['distinct']
        == summarize(duplicate)['distinct'] == 2,
        'duplicate_pairs_exact': pairs(duplicate)[0]['jaccard'] == 1,
        'empty_denominator_unknown': pairs(empty)[0]['jaccard'] is None,
        'same_time_different_asset_separate': pairs(divergent)[0]['simultaneous'] == 1
        and pairs(divergent)[0]['same_instrument'] == 0 and summarize(divergent)['distinct'] == 2,
        'adaptive_disproof_detected': adaptive({1: set(), 9: set(), 11: {(0, 'A')}})['unmatched'] == 1,
    }
    check(all(fixture.values()), 'fixture failure')
    return fixture


def main():
    check(sys.version_info[:2] == (3, 12), 'Python 3.12 required')
    check(digest((HERE / 'Plan.md').read_bytes()) == SPEC, 'plan changed')
    receipt = json.loads(read('run01/receipt.json', PIN))
    plan = json.loads(read('protocol.json', receipt['plan']))['data']
    read('Study.md', plan['spec'])
    for name, pin in plan['rules'].items():
        read('engine/' + name, pin)  # verify the source bytes only
    books = {}
    for row in receipt['records']:
        i = row['worker']
        payload = json.loads(read(f'run01/arm-{i:02}.json', row['sha']))
        check(payload['arm'] == i and i not in books and payload['plan'] == receipt['plan'],
              'arm receipt mismatch')
        books[i] = payload['books']
    check(set(books) == set(IDS), 'roster')
    strata = []
    for group, dates in plan['periods'].items():
        pins = plan['sources'][group]
        metadata = json.loads(read(f'inputs/{group}.json', pins['json']))
        features = read(f'inputs/{group}.jsonl', pins['jsonl'])
        tape = read(f'inputs/{group}.bin', pins['bin'])
        symbols = metadata['symbols']
        check(symbols == sorted(set(symbols)) and len(symbols) == 7, 'symbol ordering')
        check(len(tape) == metadata['hours'] * 56 * len(symbols), 'hourly tape')

        def quote(time, symbol):
            index, seconds = divmod(time - metadata['start'], 3600)
            check(seconds == 0 and 0 <= index < metadata['hours'], 'hourly bounds')
            offset = symbols.index(symbol) * metadata['hours'] + index
            return unpack_from('<d', tape, 56 * offset)[0]

        choices = {}
        for slot, line in zip(range(168, metadata['hours'], 6), features.splitlines(), strict=True):
            i, mood, values = json.loads(line)
            check(i == slot, 'feature chronology')
            choices[metadata['start'] + 3600 * i] = choose(symbols, mood, values)
        for k, phase in enumerate(('explore', 'validation', 'later')):
            strata.append(study(group, phase, dates[k], dates[k+1], choices, books, plan, quote))
    totals = {
        'standard_ledgers_reconciled': sum(len(s['ledger_audit']) for s in strata),
        'every_adaptive_choice_repeated': all(s['adaptive_choices']['unmatched'] == 0
            and s['adaptive_choices']['count'] > 0 for s in strata),
        'every_adaptive_open_repeated': all(s['adaptive_opens']['unmatched'] == 0
            and s['adaptive_opens']['count'] > 0 for s in strata),
        'every_control_below_observed': all(c['matched'] < s['adaptive_choices']['matched']
            for s in strata for c in s['cyclic_control']),
    }
    report = {
        'scope': 'PIP-164 / vote_overlap / run01, retrospective paper histories only',
        'checks': totals, 'synthetic_tests': synthetic(),
        'receipt_sha256': PIN, 'plan_sha256': SPEC, 'source_protocol_sha256': receipt['plan'],
        'script_sha256': digest(Path(__file__).read_bytes()),
        'strategy_ids': dict(enumerate(plan['arms'], 1)), 'strata': strata,
        'live_vote_timing': None, 'permission_to_trade': False,
    }
    data = (json.dumps(report, allow_nan=False, indent=2) + '\n').encode('utf-8')
    dest = HERE / 'Checks.json'
    if dest.exists():
        check(dest.read_bytes() == data, 'result differs, keep the original and investigate')
    else:
        with dest.open('xb') as f:
            f.write(data)
    print(json.dumps(totals))
    print('Checks.json SHA-256', digest(data))


if __name__ == '__main__':
    main()
