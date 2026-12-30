"""Offline signed quote-flow comparator. Only writes under this directory."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import csv
import io
import json
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
import native
import spot
from native import CH, S, T, D, ok, sha, iso

PERIODS = ('dev', 'a', 'b', 'ab', 'dec')
NAME = 'SOL/USDC buyer pressure reversal'
METHOD = ('At 00, 06, 12 and 18 UTC require at least 55% taker-buy quote share '
          'over the prior 6 h after at most 50% over the preceding 18 h. '
          'Require $500 in the most recent closed five-minute bar.')
ASSUMPTIONS = ('Each replay opens with $8 including 0.010 SOL. One native.path position, '
               '10% cap up to $0.82 including fee and temporary wrap, $0.42 minimum, '
               '50,000 lamports per side and 0.10% route cost per leg. Enter after one '
               'five-minute bar, stop at -12%, target +18%, hold at most 72 h. '
               'Stress deducts an extra 1% from each sale.')
LIMITS = ('Binance spot taker activity and prices are proxies. No evidence of actual '
          'Solana fills, account availability or scanner approval. Historical dates '
          'overlap other research. These returns exclude changes in the idle SOL price.')


def save(name, data):
    dest = HERE / name
    ok(dest.resolve().parent == HERE and dest.resolve() == dest, 'destination')
    raw = (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()
    if dest.is_file():
        ok(dest.read_bytes() == raw, 'changed result ' + name)
    else:
        with dest.open('xb') as out:
            out.write(raw)
    return sha(raw)


def hashes():
    files = [HERE / f for f in ('Plan.md', 'flow.py', 'test_flow.py')]
    files += [ROOT / f for f in ('Protocol.md', 'Native.md', 'native.py', 'spot.py', 'tail.py')]
    return {f.relative_to(ROOT).as_posix(): sha(f.read_bytes()) for f in files}


def freeze():
    ok(not (HERE / 'freeze.json').exists(), 'already frozen')
    ok(not (HERE / 'ledger.json').exists(), 'already evaluated')
    return save('freeze.json', dict(utc=datetime.now(timezone.utc).isoformat(),
                                    files=hashes(), strategies_tested=1, order=PERIODS))


def archive_names(first, end):
    for m in native.months(iso(first)[:7], min('2026-11', iso(end-1)[:7])):
        yield spot.filename('SOLUSDC', m)
    for t in range(max(native.stamp('2026-12-01'), first), end, D):
        yield 'SOLUSDC-5m-' + iso(t)[:10] + '.zip'


def read_flow(q, lo, end):
    """Aggregate exact quote dollars from verified bars into closed six-hour buckets."""
    bins, sources = {}, {}
    first = lo - D
    for name in archive_names(first, end):
        path = spot.FOLDER / name
        check = spot.FOLDER / (name + '.CHECKSUM')
        ok(path.resolve() == path and check.resolve() == check, 'archive path')
        zipped = path.read_bytes()
        digest = sha(zipped)
        ok(check.read_text('ascii').split() == [digest, name], 'checksum mismatch')
        sources[name] = digest
        units = 1000 if name[11:15] == '2024' else 1000000
        with zipfile.ZipFile(io.BytesIO(zipped)) as z:
            ok(z.namelist() == [name[:-4] + '.csv'], 'csv member')
            with z.open(z.filelist[0]) as member:
                for row in csv.reader(io.TextIOWrapper(member, encoding='ascii')):
                    t, rem = divmod(int(row[0]), units)
                    if not first <= t < end or t not in q:
                        continue
                    ok(not rem and not t % S and int(row[6])+1 == (t+S)*units, 'bar time')
                    try:
                        total, buys = Decimal(row[7]), Decimal(row[10])
                    except InvalidOperation:
                        continue
                    if not (total.is_finite() and buys.is_finite() and 0 <= buys <= total
                            and total > 0 and int(row[8]) > 0 and Decimal(row[5]) > 0):
                        continue
                    ok(float(total) == q[t][4], 'price tape mismatch')
                    key = (t // CH) * CH
                    n, dollars, buyer, mask = bins.get(key, (0, 0, 0, 0))
                    bit = 1 << ((t-key) // S)
                    ok(not mask & bit, 'duplicate flow bar')
                    bins[key] = (n+1, dollars+total, buyer+buys, mask | bit)
    return bins, sources


def evaluate(q, bins, t):
    """Use precisely four complete prior buckets, including neither t nor later bars."""
    group = [bins.get(t - i*CH) for i in (1, 2, 3, 4)]
    if t-S not in q or any(x is None or x[0] != CH//S for x in group):
        return dict(t=t, status='missing')
    _, total, buyer, _ = group[0]
    past = sum(x[1] for x in group[1:])
    old_buyer = sum(x[2] for x in group[1:])
    if q[t-S][4] < 500:
        status = 'liquidity'
    elif 20*buyer >= 11*total and 2*old_buyer <= past:
        status = 'signal'
    else:
        status = 'inactive'
    return dict(t=t, status=status, quote6=str(total), buy6=str(buyer),
                quote18=str(past), buy18=str(old_buyer), last_quote=q[t-S][4])


def decision_grid(lo, hi):
    ok(lo % CH == hi % CH == 0 and hi > lo + T + S, 'period')
    return range(lo, hi - T - S + 1, CH)


def period(p):
    lo, hi = native.bounds(p)
    q = native.tape(p)
    grid = decision_grid(lo, hi)
    bins, sources = read_flow(q, lo, grid[-1])
    checks = [evaluate(q, bins, t) for t in grid]
    counts = Counter(c['status'] for c in checks)
    ticks = [c['t'] for c in checks if c['status'] == 'signal']
    gaps = [t for t in range(lo, hi, S) if t not in q]
    coverage = dict(begin=iso(lo), end_exclusive=iso(hi), decisions=len(grid),
                    embargoed=(hi-lo)//CH - len(grid), missing_inputs=counts['missing'],
                    valid_inputs=len(grid)-counts['missing'], liquidity_rejections=counts['liquidity'],
                    inactive=counts['inactive'], signals=len(ticks),
                    flow_bars_required=(grid[-1]-lo+D)//S, flow_bars=sum(x[0] for x in bins.values()),
                    execution_bars_required=(hi-lo)//S, missing_execution_bars=len(gaps))
    ledger = dict(coverage=coverage, checks=checks, sources=sources, gaps=gaps, cash_net=0)
    if gaps:
        return ledger, dict.fromkeys(('n','wins','net','stress','no_best'))
    cases = {k: native.path(q, ticks, lo, hi, fr) for k, fr in native.CASES.items()}
    primary = cases['primary']
    hold = native.path(q, [lo], lo, hi, native.CASES['primary'], benchmark=True)
    ci = native.ci(primary['trades'], lo, hi)
    ledger.update(cases=cases, hold=hold, ci95=ci)
    metrics = dict(n=primary['n'], wins=primary['win'], net=primary['net'],
                   stress=cases['stress']['net'], no_best=primary['no_best'])
    return ledger, metrics


def run():
    seal = (HERE / 'freeze.json').read_bytes()
    record = json.loads(seal)
    ok(record['files'] == hashes() and record['order'] == list(PERIODS)
       and record['strategies_tested'] == 1, 'freeze mismatch')
    ledger, metrics = {}, {}
    for p in PERIODS:
        ledger[p], metrics[p] = period(p)
        print(p, metrics[p], ledger[p]['coverage'], flush=True)
    key = save('ledger.json', dict(freeze_sha256=sha(seal), periods=ledger))
    summary = dict(name=NAME, method=METHOD, assumptions=ASSUMPTIONS, limitations=LIMITS,
                   strategies_tested=1, periods=metrics, ledger_sha256=key, freeze_sha256=sha(seal),
                   coverage={p: row['coverage'] for p, row in ledger.items()})
    print('summary', save('summary.json', summary))


if __name__ == '__main__':
    if sys.argv[1:] == ['freeze']:
        print('frozen', freeze())
    elif sys.argv[1:] == ['run']:
        run()
    else:
        raise SystemExit('Use freeze before run.')
