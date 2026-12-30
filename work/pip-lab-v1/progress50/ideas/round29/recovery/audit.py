"""Offline ledger challenge. No imports from pricing or strategy code."""
import contextlib
import csv
import hashlib
import io
import json
import runpy
import sys
from collections import Counter, defaultdict
from datetime import datetime as dt, timedelta
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Requires Python 3.12 -B -I -S")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
R25, R27 = ROOT/'ideas/round25', ROOT/'ideas/round27'
P25 = 'da377de3f68d1d13aa03a43f44ed0e0b032cde79aa44936bd9453e4bfc09ee5c'
P27 = '4dae1f42bc6f1bf52d2aac6e2b3e6a1dcdca05a9e3c0ef607e1ef166939300a7'
PICKS = '25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993'
PRICES = '9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42'
OFFERED = '058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e'
CHOICES = 'b5246c877e0a2dac549d5828252ebc3b4168c93197122397fc66b1ea2ce92165'
H = timedelta(hours=1)
END = dt.fromisoformat('2026-12-01T00:00Z')
START = {'full': '2025-08-01T00:00Z', 'restart': '2026-08-01T00:00Z'}
ORDER = ('daily', 'crossed', 'round25', 'unextended', 'round27')
CAP = D('0.62')


def check(file, expected):
    data = file.read_bytes()
    assert hashlib.sha256(data).hexdigest() == expected, file
    return data


def rows(file, pin):
    return csv.DictReader(io.StringIO(check(file, pin).decode('utf-8-sig')), strict=True)


def prepare():
    # Invoke the two sealed, ledger-only audits. Neither can load market bars.
    rel25 = json.loads(check(R25/'Release.json', P25))['files']
    rel27 = json.loads(check(R27/'Release.json', P27))['files']
    check(R25/'recovery/verify.py', rel25['recovery/verify.py'])
    check(R27/'recovery/audit.py', rel27['recovery/audit.py'])
    path = R25/'recovery/Controls.csv'
    controls = {(r['window'], r['feed'], int(r['micro'])): r
                for r in rows(path, rel25['recovery/Controls.csv'])}
    assert len(controls) == 8
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(str(R25/'recovery/verify.py'))['main']()
    shared, archive, prior = runpy.run_path(str(R27/'recovery/audit.py'))['inspect']()
    assert len(archive) == 2514 and prior['extended'] == 578
    picks = {r['decision']: r for r in rows(ROOT/'source/Picks.csv', PICKS)}
    assert len(picks) == 1948
    return shared, archive, picks, controls, rel27


def value(r, status):
    if status != 'bought':
        assert status in ('close', 'open')
        return status, None
    d = dt.fromisoformat(r['decision'])
    entry, exit_time = dt.fromisoformat(r['entry']), dt.fromisoformat(r['exit'])
    assert entry == d+H and entry <= exit_time <= entry+24*H < END
    assert r['reason'] == ('time' if exit_time == entry+24*H else 'stop')
    return status, (r['entry'], r['exit'], r['reason'],
                    *(D(r[f]) for f in ('units', 'buy', 'sell', 'debit', 'credit', 'net', 'gross')))


def case(r):
    return r['window'], r['feed'], int(r['micro'])


def opportunities(price_pin, schedule_pin, archive, picks):
    """For recall only. Join released daily records, never reconstruct quotes."""
    receipt = json.loads(check(ROOT/'robustness/round29/Prices.json', PRICES))
    assert price_pin == receipt['table'] == OFFERED and schedule_pin == CHOICES
    assert D(receipt['cap']) == CAP and receipt['missing'] == receipt['unresolved'] == 0
    for name, digest in receipt['inputs'].items():
        check(ROOT/name, digest)
    origins, outcomes = Counter(), Counter()
    schedule = {}
    for row in rows(HERE.parent/'breadth/Choices.csv', schedule_pin):
        stamp = row['decision']
        assert stamp not in schedule and stamp in picks
        assert all(row[f] in ('', picks[stamp][f]) for f in ('kucoin', 'binance'))
        schedule[stamp] = row
    assert list(schedule) == list(picks)
    eligible = {(f, fee, t, r[f], CAP) for t, r in picks.items()
                if dt.fromisoformat(t) + 25*H < END
                for f in ('kucoin', 'binance') if r[f] for fee in (0, 200)}
    assert len(eligible) == 3560
    actual, detail = {}, defaultdict(Counter)
    for r in rows(ROOT/'robustness/round29/Opportunities.csv', price_pin):
        feed, fee, t, symbol = r['feed'], int(r['micro']), r['decision'], r['symbol']
        key = feed, fee, t, symbol, CAP
        assert key in eligible and key not in actual and r['origin']
        assert r['status'] in ('ok', 'open', 'close')
        if r['status'] != 'ok':
            assert not any(r[f] for f in 'entry exit reason units buy sell debit credit net gross'.split())
        else:
            assert D('.42') < D(r['debit']) <= CAP and D(r['units']) > 0
            assert D(r['net']) == D(r['credit']) - D(r['debit'])
        result = value(r, 'bought' if r['status'] == 'ok' else r['status'])
        assert all(v == result for v in archive.get(key, {}).values()), ('opportunity differs', key)
        if key in archive:
            assert r['origin'] == next(label for label in ORDER if label in archive[key])
        else:
            assert r['origin'] in ('archive', 'new')
        origins[r['origin']] += 1
        outcomes[r['status']] += 1
        actual[key] = result
        for window in START:
            if t < START[window]:
                continue
            facts = detail[window, feed, fee]
            facts['possible'] += 1
            facts['prior'] += int(key in archive)
            if schedule[t][feed] == symbol:
                facts['retained'] += 1
                facts['retained_prior'] += int(key in archive)
                facts['retained_' + r['status']] += 1
                facts['retained_' + r['origin']] += 1
    assert actual.keys() == eligible and len(archive.keys() & actual.keys()) == 2426
    assert len(actual) == receipt['size'] and outcomes == receipt['statuses'] and origins == receipt['origin']
    return schedule, actual, detail


def challenge(folder, pin, shared, archive, picks, controls):
    # Test records against the archive as it stood *before* this folder's release.
    report = json.loads(check(folder/'Agreement.json', pin))
    receipt = json.loads(check(folder/'retest/Receipt.json', report['primary']))
    files = report['files']
    assert all(receipt['files'][k] == files[k] for k in ('Sales.csv', 'Reviews.csv', 'Accounts.csv'))
    is27 = folder == R27
    computed, sold = {}, {}
    if is27:
        for r in rows(folder/'retest/New.csv', receipt['new_hash']):
            k = r['feed'], int(r['micro']), r['decision'], r['symbol'], D(r['cap'])
            assert k not in archive and k not in computed, ('unnecessary or duplicate pricing', k)
            computed[k] = value(r, 'bought' if r['status'] == 'ok' else r['status'])
    else:
        assert receipt['new_keys'] == 0 and receipt['flagged'] == 0 and not receipt['problems']
        schedule, offered, _ = opportunities(receipt['opportunities'], receipt['schedule'], archive, picks)
    assert len(computed) == receipt['new_keys']
    for r in rows(folder/'Sales.csv', files['Sales.csv']):
        key = case(r), r['decision']
        assert key not in sold and not int(r.get('extended', 0))
        sold[key] = r
    results, first_priced = {}, set()
    stats = defaultdict(Counter)
    settled = defaultdict(lambda: D(8))
    busy, prev = {}, {}
    for r in rows(folder/'Reviews.csv', files['Reviews.csv']):
        path = case(r)
        window, feed, fee = path
        stamp, symbol, status = r['decision'], r['symbol'], r['status']
        t = dt.fromisoformat(stamp)
        assert path in controls and t == prev.get(path, dt.fromisoformat(START[window])-6*H) + 6*H
        prev[path] = t
        assert symbol == (shared.get(stamp, '') if is27 else schedule[stamp][feed])
        assert ((path, stamp) in sold) == (status == 'bought')
        if status in ('blank', 'busy', 'late'):
            continue
        assert symbol and t+25*H < END and (path not in busy or busy[path] < t)
        cap = min(CAP, settled[path]/10)
        k = feed, fee, stamp, symbol, cap
        if status == 'bought':
            sale = sold.pop((path, stamp))
            assert D(sale['cap']) == cap and sale['symbol'] == symbol
            settled[path] = D(sale['settled'])
            busy[path] = dt.fromisoformat(sale['exit'])
            payload = value(sale, status)
        else:
            payload = value(r, status)
        assert results.setdefault(k, payload) == payload
        assert all(v == payload for v in archive.get(k, {}).values()), ('reused result differs', k)
        if not is27:
            assert offered[k] == payload and r['used'] and r['used'] != 'computed'
        if r['used'] == 'computed':
            assert k not in first_priced and computed[k] == payload
            first_priced.add(k)
        if k in computed:
            assert k in first_priced and computed[k] == payload
        if k in archive:
            stats[path]['prior'] += 1
        elif k in computed:
            stats[path]['new'] += 1
        elif is27:
            assert r['used'] in ('archive', 'shared_day'), ('unverified origin', k, r['used'])
            stats[path]['other_archive'] += 1
        else:
            stats[path]['other_offered'] += 1
    assert not sold and first_priced == computed.keys()
    assert set(prev) == set(controls) and all(t == END-6*H for t in prev.values())
    accounts = set()
    for r in rows(folder/'Accounts.csv', files['Accounts.csv']):
        path = case(r)
        assert path not in accounts and D(r['cash']) == settled[path]
        assert int(r['missing']) == int(r['unresolved']) == 0
        assert D(r['passive']) == D(controls[path]['passive'])
        assert D(r['control']) == D(controls[path]['cash'])
        accounts.add(path)
    assert accounts == controls.keys()
    return results, computed, stats


def inventory():
    shared, archive, picks, controls, release = prepare()
    results, computed, stats = challenge(R27, release['Agreement.json'], shared, archive, picks, controls)
    extra = results.keys() - archive.keys()
    assert extra == computed.keys() and len(extra) == 2 and len(results) == 1880
    for k, v in results.items():
        archive[k]['round27'] = v
    return shared, archive, picks, controls


def preflight(archive, picks, controls):
    summary = []
    for (window, feed, fee), control in controls.items():
        totals = Counter()
        canonical = []
        for stamp, r in picks.items():
            if stamp < START[window] or not r[feed]:
                continue
            assert dt.fromisoformat(stamp) + 25*H < END
            key = feed, fee, stamp, r[feed], CAP
            groups = archive.get(key, {})
            origin = next((g for g in ORDER if g in groups), 'uncovered')
            totals['possible'] += 1
            totals[origin] += 1
            result = groups.get(origin)
            if result:
                totals[result[0]] += 1
            canonical.append(repr((key, sorted(groups), result)))
        assert totals['possible'] == sum(totals[k] for k in ('bought', 'close', 'open', 'uncovered'))
        names = ('possible', 'bought', 'close', 'open', 'uncovered', *ORDER)
        summary.append(dict(window=window, feed=feed, micro=fee, sales=control['sales'],
                            cash=control['cash'], passive=control['passive'],
                            **{s: totals[s] for s in names},
                            sha256=hashlib.sha256('\n'.join(canonical).encode()).hexdigest()))
    return summary


if __name__ == '__main__':
    shared, archive, picks, controls = inventory()
    if sys.argv[1:] in (['--opportunities'], ['--save-overlap']):
        _, _, detail = opportunities(OFFERED, CHOICES, archive, picks)
        fields = ('possible', 'prior', 'retained', 'retained_prior', 'retained_archive',
                  'retained_new', 'retained_ok', 'retained_close', 'retained_open')
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(('window', 'feed', 'micro', *fields))
        for k in controls:
            v = detail[k]
            assert v['retained'] == v['retained_prior'] + v['retained_archive'] + v['retained_new']
            writer.writerow((*k, *(v[name] for name in fields)))
        print(stream.getvalue())
        out = HERE/'Overlap.csv'
        if sys.argv[1] == '--save-overlap' and not out.exists():
            with out.open('xb') as f:
                f.write(stream.getvalue().encode('ascii'))
        if out.exists():
            assert out.read_bytes() == stream.getvalue().encode('ascii')
    elif len(sys.argv) == 3 and sys.argv[1] == '--challenge':
        used, fresh, detail = challenge(HERE.parent, sys.argv[2], shared, archive, picks, controls)
        print('Unique used keys', len(used), 'prior', len(used.keys() & archive.keys()), 'new', len(fresh))
        for k, v in detail.items():
            print(k, dict(v))
    else:
        assert sys.argv[1:] in ([], ['--save-preflight'])
        report = preflight(archive, picks, controls)
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, list(report[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(report)
        payload = stream.getvalue().encode('ascii')
        print(stream.getvalue())
        out = HERE/'Inventory.csv'
        if sys.argv[1:] and not out.exists():
            with out.open('xb') as f:
                f.write(payload)
        if out.exists():
            assert out.read_bytes() == payload
