"""Restrict overlap diagnostics to the shortest prefix that was actually reviewed."""
from collections import Counter
from datetime import datetime, UTC
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent


def verify(condition):
    if not condition:
        raise ValueError('censoring check failed')


def pin(name, expected):
    path = HERE / name
    verify(path == path.resolve())
    raw = path.read_bytes()
    verify(sha256(raw).hexdigest() == expected)
    return raw


def inspect(snapshots, limits, ids):
    n = min(limits[i] for i in ids)
    counts = Counter()
    branches = Counter()
    for time, decisions in snapshots[:n]:
        counts.update((time, decisions[i]) for i in ids if i in decisions)
        if 11 in decisions:
            branches['choices'] += 1
            if decisions[11] in (decisions.get(1), decisions.get(9)):
                branches['shared'] += 1
    return dict(
        reviews=n, selected=counts.total(), distinct_keys=len(counts),
        repeated_keys=sum(k >= 2 for k in counts.values()),
        adaptive_choices=branches['choices'], shared_component_choices=branches['shared'],
        warning=bool(branches['shared']),
    )


def main():
    verify(sys.version_info[:2] == (3, 12))
    spec = '945bc35f18bfd8bf338a6227dc52107c9c013f120cc4723a665d8b26b22490ac'
    base = '94ceee5b808537c6a705bcb130434d07874cc00e6e4feaef18681b69c3ac5fa9'
    pin('Censoring.md', spec)
    data = json.loads(pin('Checks.json', base))
    pin('overlap.py', data['script_sha256'])
    # Load only the team's own hashed reconstruction, never the studied source.
    own = runpy.run_path(str(HERE / 'overlap.py'))
    read, ts, choose = (own[name] for name in ('read', 'ts', 'choose'))
    receipt = json.loads(read('run01/receipt.json', data['receipt_sha256']))
    plan = json.loads(read('protocol.json', receipt['plan']))['data']
    trial = [(0, {1: 'A', 9: 'D', 11: 'B'}), (21600, {1: 'A', 11: 'A'})]
    short = inspect(trial, {1: 2, 9: 1, 11: 2}, [1, 9, 11])
    full = inspect(trial, {1: 2, 9: 2, 11: 2}, [1, 9, 11])
    verify(short['reviews'] == 1 and not short['warning'] and short['distinct_keys'] == 3)
    verify(full['reviews'] == 2 and full['warning'] and full['distinct_keys'] == 4)
    records = []
    example = {}
    for group in ('majors', 'solana'):
        pins = plan['sources'][group]
        meta = json.loads(read(f'inputs/{group}.json', pins['json']))
        features = read(f'inputs/{group}.jsonl', pins['jsonl'])
        snapshots = {}
        for line in features.splitlines():
            slot, mood, rows = json.loads(line)
            time = meta['start'] + slot * 3600
            snapshots[time] = choose(meta['symbols'], mood, rows)
        for s in data['strata']:
            if s['basket'] != group:
                continue
            times = range(ts(s['from_utc']), ts(s['until_exclusive_utc']), 21600)
            period = [(time, snapshots[time]) for time in times]
            limits = {int(i): ledger['recorded_reviews'] for i, ledger in s['ledger_audit'].items()}
            triple = inspect(period, limits, [1, 9, 11])
            all_arms = inspect(period, limits, range(1, 13))
            verify(triple['reviews'] == limits[11])
            verify(triple['adaptive_choices'] == s['ledger_audit']['11']['recorded_signals'])
            records.append(dict(
                basket=group, phase=s['phase'], shortest_component_period=triple,
                shortest_twelve_period=all_arms, calendar_reviews=len(period),
                full_calendar=s['signal_keys']['rows'], recorded_opens=s['open_keys']['rows'],
                priced_sales=s['sale_paths']['rows'], unpriced=s['missing']['incomplete_ledgers'],
            ))
            if group == 'majors' and s['phase'] == 'later':
                when, symbol = s['adaptive_opens']['first_unmatched']
                time = int(datetime.fromisoformat(when).timestamp())
                verify(snapshots[time][9] == snapshots[time][11] == symbol)
                ledger_rows = {}
                for record in receipt['records']:
                    i = record['worker']
                    if i not in (9, 11):
                        continue
                    arm = json.loads(read(f'run01/arm-{i:02}.json', record['sha']))
                    [ledger] = [q for q in arm['books'][group]['outcomes']
                                if q['scenario'] == 'standard' and q['phase'] == 'later']
                    [held] = [q for q in ledger['trades'] if q[0] <= time <= q[3]]
                    d, asset, entry, close, reason, size, _, net, _ = held
                    if i == 9:
                        verify(d < time and close == time and asset != symbol)
                    else:
                        verify(d == time and entry == time + 3600 and asset == symbol)
                    ledger_rows[i] = dict(symbol=asset, reason=reason, stake_microdollars=size,
                                          gain_microdollars=net, account_microdollars=ledger['net'],
                                          entry=datetime.fromtimestamp(entry, UTC).isoformat(),
                                          sale=datetime.fromtimestamp(close, UTC).isoformat())
                verify(set(ledger_rows) == {9, 11})
                example = dict(decision=when, choice=symbol, overlapping_positions=ledger_rows)
    report = dict(
        plan_sha256=spec, parent_result_sha256=base, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        follows_up_same_calendar=True, shared_time_periods=records, example=example,
        synthetic_early_halt=short, synthetic_no_halt=full,
    )
    payload = (json.dumps(report, indent=2) + '\n').encode()
    output = HERE / 'Censoring.json'
    if output.exists():
        verify(output.read_bytes() == payload)
    else:
        with output.open('xb') as handle:
            handle.write(payload)
    print('Censoring.json SHA-256', sha256(payload).hexdigest())


if __name__ == '__main__':
    main()
