"""PIP-343. Check stored opportunities and clocks only. No price reads or scoring."""
from collections import Counter, defaultdict
from datetime import datetime as dt, timedelta
from decimal import Decimal as D
from pathlib import Path
import csv
import hashlib
import io
import json
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Use Python 3.12 -B -I -S")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H = timedelta(hours=1)
START = dt.fromisoformat('2025-08-01T00:00Z')
RESET = dt.fromisoformat('2026-08-01T00:00Z')
END = dt.fromisoformat('2026-12-01T00:00Z')
PINS = {
    'source/Agreement.json': 'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3',
    'source/Picks.csv': '25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993',
    'ideas/round25/recovery/Controls.csv': '641211d7594e5facc77e49d202deb71935aa1184defd9880ce69282ad48c39cd',
    'robustness/round29/Prices.json': '9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42',
    'robustness/round29/Opportunities.csv': '058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e',
    'ideas/round31/Plan.md': '2e94042079d88e30b465b362bd9241fdaf4f9f91bff15e10e6bc14633bfa1c4e',
}


def checked(file, sha=None):
    if sha:
        assert PINS.setdefault(file, sha) == sha
    data = (ROOT/file).read_bytes()
    assert hashlib.sha256(data).hexdigest() == PINS[file], file
    return data


def rows(file, sha=None):
    return csv.DictReader(io.StringIO(checked(file, sha).decode('utf8')), strict=True)


def controls():
    agreement = json.loads(checked('source/Agreement.json'))
    first = json.loads(checked('source/Receipt.json', agreement['primary']))['files']
    other = 'evidence/round21/calculator/'
    second = json.loads(checked(other+'Receipt.json', agreement['secondary']))['outputs']
    keys = {(w, f, m) for w in ('full', 'restart') for f in ('kucoin', 'binance') for m in ('0', '200')}
    def index(records, kind):
        result = {}
        for r in records:
            if kind == 'daily' and (r['signal'] != r['execution'] or r['mode'] != 'daily'):
                continue
            k = r['window'], r.get('feed', r.get('execution')), r['micro']
            assert k in keys and k not in result
            result[k] = r
        assert result.keys() == keys
        return result
    a = index(rows('source/Accounts.csv', first['Accounts.csv']), 'daily')
    b = index(rows(other+'Accounts.csv', second['Accounts.csv']), 'daily')
    c = index(rows('ideas/round25/recovery/Controls.csv'), 'control')
    passive = index(rows(other+'Passive.csv', second['Passive.csv']), 'passive')
    for k in keys:
        for name in ('sales', 'cash', 'passive', 'missing', 'unresolved'):
            assert D(a[k][name]) == D(b[k][name]) == D(c[k][name])
        assert int(c[k]['missing']) == int(c[k]['unresolved']) == 0
        s = passive[k]
        assert s['symbol'] == 'SOL' and D(s['settled']) == D(c[k]['passive'])
        assert dt.fromisoformat(s['entry']) == (START if k[0] == 'full' else RESET) + H
        assert dt.fromisoformat(s['exit']) == END - H


def eligible(d, sale, now, start):
    return d >= start and now - 672*H <= sale < now


def pairs():
    verified = json.loads(checked('robustness/round29/Prices.json'))
    assert verified['cap'] == '0.62' and verified['missing'] == verified['unresolved'] == 0
    checked('robustness/round29/Scope.md', verified['scope'])
    checked('ideas/round31/Plan.md')
    assert verified['inputs']['source/Agreement.json'] == PINS['source/Agreement.json']
    names = set()
    schedule = rows('source/Picks.csv')
    for index, r in zip(range((END-START)//(6*H)), schedule, strict=True):
        d = START + index*6*H
        assert r['decision'] == d.strftime('%Y-%m-%dT%H:%MZ')
        for feed in ('kucoin', 'binance'):
            if r[feed] and d + 25*H < END:
                assert r[feed] in ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
                names.add((feed, d, r[feed]))
    found = defaultdict(dict)
    statuses = Counter()
    for r in rows('robustness/round29/Opportunities.csv', verified['table']):
        d = dt.fromisoformat(r['decision'])
        key = r['feed'], d, r['symbol']
        m, flag = r['micro'], r['status']
        assert key in names and m in ('0','200') and m not in found[key]
        assert flag in ('ok','close','open')
        statuses[flag] += 1
        if flag == 'ok':
            e, x = dt.fromisoformat(r['entry']), dt.fromisoformat(r['exit'])
            assert e == d+H and e <= x <= e+24*H < END
            assert r['reason'] == ('time' if x == e+24*H else 'stop')
            units, buy = D(r['units']), D(r['buy'])
            assert D('.42') <= units * buy < D(r['debit']) <= D('.62')
            assert D(r['debit']) == units*buy*D('1.001') + D(m)/1000000
            assert D(r['sell']) > 0 and D(r['net']).is_finite()
        else:
            assert all(not r[f] for f in 'entry exit reason units buy sell debit credit net gross'.split())
        found[key][m] = r
    assert found.keys() == names and statuses == verified['statuses']
    assert statuses.total() == verified['size'] == 2*len(names)
    counts = defaultdict(Counter)
    for (feed, d, coin), both in found.items():
        assert both.keys() == {'0', '200'}
        a, b = both['0'], both['200']
        for w, start in [('full', START), ('restart', RESET)]:
            if d < start:
                continue
            stats = counts[w,feed]
            stats['offered'] += 1
            if a['status'] != 'ok' or b['status'] != 'ok':
                stats['discarded'] += 1
                if a['status'] != b['status']:
                    stats['asymmetric'] += 1
                    print('Discard both:', feed, d.isoformat(), coin, a['status'], b['status'])
                stats['refused_close' if 'close' in (a['status'], b['status']) else 'refused_open'] += 1
                continue
            assert all(a[f] == b[f] for f in ('entry','exit','reason'))
            assert all(D(a[f]) == D(b[f]) for f in ('buy','sell'))
            stats['joint'] += 1
            stats['different_units'] += D(a['units']) != D(b['units'])
            stats[a['reason']] += 1
            sale = max(dt.fromisoformat(r['exit']) for r in (a,b))
            stats['exit_on_review'] += sale.hour % 6 == 0
            stats['crosses_restart'] += d < RESET <= sale
            visible = start + ((sale-start)//(6*H) + 1)*6*H
            assert not eligible(d, sale, visible-6*H, start)
            assert eligible(d, sale, visible, start)
            assert eligible(d, sale, sale+672*H, start) and not eligible(d, sale, sale+673*H, start)
            if d < RESET <= sale:
                assert not eligible(d, sale, visible, RESET)
            stats['no_later_review'] += visible >= END
    table = io.StringIO(newline='')
    writer = csv.writer(table, lineterminator='\n')
    cols = 'offered joint discarded refused_close refused_open asymmetric time stop different_units exit_on_review crosses_restart no_later_review'.split()
    writer.writerow(['window','feed',*cols])
    for (w,feed), c in sorted(counts.items()):
        assert c['joint'] + c['discarded'] == c['offered']
        assert c['time'] + c['stop'] == c['joint']
        writer.writerow([w,feed,*(c[f] for f in cols)])
    return table.getvalue()


if __name__ == '__main__':
    controls()
    result = pairs()
    print(result)
    for name, data in [('Pairs.csv',result), ('Pins.json', json.dumps(PINS, sort_keys=True, indent=2)+'\n')]:
        out = HERE/name
        if sys.argv[1:] == ['--save'] and not out.exists():
            with out.open('xb') as stream:
                stream.write(data.encode('utf8'))
        if out.exists():
            assert out.read_bytes() == data.encode('utf8')
