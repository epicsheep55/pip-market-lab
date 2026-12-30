"""Python 3.12 -B -I -S challenge.py

Build CSV proposals in memory from frozen choices or synthetic rows only.
Never read prices, recompute an account or rebuild a missing decision list.
"""
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
CLOCK = {
    'early': (datetime(2024, 7, 8), 1528),
    'later': (datetime(2025, 8, 1), 2056),
}
HEADER = 'rule,decision_utc,symbol\n'
PINS = {
    'index.py': 'f365ce90ec413adaa3a06c868d1b47384bb7cd97607aaa44b133950ebac09bcf',
    'Catalog.json': 'f0c4148b67071fc6071a84005b928ca8712c8c1a4494b09f5c6d4ff68854c044',
}


def import_released():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    source = ROOT / 'lookup/index.py'
    for name, expected in PINS.items():
        path = source.parent / name
        raw = path.read_bytes()
        assert sha256(raw).hexdigest() == expected, name + ' revision changed'
        print(name, expected)
    catalog = json.loads((source.parent / 'Catalog.json').read_bytes())
    assert catalog['checker'] == PINS['index.py']
    sys.path.insert(0, str(source.parent))
    import index
    assert Path(index.__file__).resolve() == source
    return index.check, catalog['registry']


def calendar(period):
    start, length = CLOCK[period]
    return tuple((start + timedelta(hours=6*i)).strftime('%Y-%m-%dT%H:%MZ') for i in range(length))


def frozen(path, clock_key, field, **filters):
    with (ROOT / path).open(encoding='ascii', newline='') as f:
        saved = [(r['decision_utc'], r[field]) for r in csv.DictReader(f, strict=True)
                 if all(r[k] == v for k, v in filters.items())]
    assert tuple(t for t, s in saved) == calendar(clock_key)
    return tuple(s for t, s in saved)


def proposal(label, period, picks):
    return (HEADER + ''.join(f'{label},{t},{s}\n' for t, s in zip(calendar(period), picks, strict=True))).encode('ascii')


def altered(symbols):
    picks = list(symbols)
    i = next(i for i, s in enumerate(picks) if s)
    picks[i] = 'BTC' if picks[i] != 'BTC' else 'ETH'
    return tuple(picks)


def no_account(row):
    return not row['references'] and not row['recorded']


def linked(row, key, source):
    return key in row['exact'] and row['recorded'] == [key] and row['references'] == [source]


def rejected(call):
    try:
        call()
    except (AssertionError, KeyError, ValueError):
        return True
    return False


def challenge(lookup, registry):
    passed = []
    seen_continuations = set()
    expected_continuations = {
        (p, scope, fee) for p in CLOCK
        for scope in ('all', 'blocked/bnb', 'blocked/btc', 'blocked/eth', 'blocked/sol',
                      'blocked/tao', 'blocked/xrp', 'blocked/zec', 'blocked/tao_zec')
        for fee in ((0, 200, 310, 3100) if scope == 'all' else (0, 200))
    }

    def check(period, scope, fee, exit_rule, blobs):
        results = lookup(period, scope, fee, exit_rule, blobs)
        for row in results.values():
            assert (row['period'], row['scope'], row['fee'], row['exit_rule']) == (period, scope, fee, exit_rule)
            for key, path in zip(row['recorded'], row['references'], strict=True):
                source, = [r for r in registry if r['period'] == period and r['label'] == key]
                assert source['scope'] == scope and source['signature'] == row['fingerprint']
                assert source[exit_rule][str(fee)] == path and key in row['exact']
                if exit_rule == 'continuation':
                    seen_continuations.add((period, scope, fee))
        return results

    def expect(label, condition):
        assert condition, label
        passed.append(label)
        print('PASS', label)

    for period in CLOCK:
        full = frozen('support/Choices.csv', period, 'plurality', period=period)
        restricted = frozen('support/Availability-choices.csv', period, 'symbol', period=period, omitted='ZEC')
        assert 'ZEC' in full and 'ZEC' not in restricted
        clones = [proposal('second', period, full), proposal('first', period, full)]
        block = [proposal('limited', period, restricted)]
        for exit_rule, source, limited_source in (
                ('daily', 'support/Accounts.csv', 'support/Limited-accounts.csv'),
                ('continuation', 'continuation/Accounts.csv', 'continuation/Missing-accounts.csv')):
            for fee in (0, 200, 310, 3100):
                tag = f'{period} {exit_rule} {fee}'
                out = check(period, 'all', fee, exit_rule, clones)
                a, b = out['first'], out['second']
                expect(tag + ' full schedule and renamed copy',
                       linked(a, 'plurality', source) and a['keeper'] is None and b['keeper'] == 'first'
                       and a['exact'] == b['exact'] and no_account(b)
                       and a['review_group'] == b['review_group'])
                row = check(period, 'blocked/zec', fee, exit_rule, block)['limited']
                expect(tag + ' blocked schedule and charge',
                       linked(row, 'blocked/zec', limited_source) if fee in (0, 200) else no_account(row))
        for omitted in ('BNB', 'BTC', 'ETH', 'SOL', 'TAO', 'XRP', 'TAO+ZEC'):
            scope = 'blocked/' + omitted.lower().replace('+', '_')
            picks = frozen('support/Availability-choices.csv', period, 'symbol', period=period, omitted=omitted)
            assert not set(omitted.split('+')).intersection(picks)
            for fee in (0, 200):
                restricted_row = check(period, scope, fee, 'continuation', [proposal('copy', period, picks)])['copy']
                expect(f'{period} {scope} continuation {fee}',
                       linked(restricted_row, scope, 'continuation/Missing-accounts.csv'))
        new = check(period, 'all', 200, 'new', clones)
        expect(period + ' new exit withholds both accounts',
               all(no_account(row) and 'plurality' in row['exact'] for row in new.values()))
        expect(period + ' new exit withholds a blocked account',
               no_account(check(period, 'blocked/zec', 200, 'new', block)['limited']))
        mismatch = check(period, 'all', 200, 'continuation', block)['limited']
        expect(period + ' blocked decisions cannot inherit full account',
               'blocked/zec' in mismatch['exact'] and no_account(mismatch))
        reranked = check(period, 'without/zec', 200, 'daily', block)['limited']
        expect(period + ' purchase exclusion distinct from reranking', no_account(reranked))
        other = 'later' if period == 'early' else 'early'
        expect(period + ' rejected on mismatched clock',
               rejected(lambda: lookup(other, 'all', 200, 'daily', clones)))

    expect('all 40 distinct full-period continuation references reached',
           seen_continuations == expected_continuations and len(seen_continuations) == 40)

    daily_only = frozen('Nominations.csv', 'later', 'symbol', rule='original')
    flag = frozen('Nominations.csv', 'later', 'symbol', rule='robustness/peer_drop')
    early_input = frozen('support/Earlier.csv', 'early', 'symbol', rule='ideas/dip')
    p = [proposal('daily_copy', 'later', daily_only)]
    expect('ordinary daily match', linked(check('later', 'all', 200, 'daily', p)['daily_copy'], 'original', 'Accounts.csv'))
    expect('no continuation result inherited from daily match',
           no_account(check('later', 'all', 200, 'continuation', p)['daily_copy']))
    inp = check('early', 'all', 200, 'daily', [proposal('copy', 'early', early_input)])['copy']
    expect('earlier input-only list still has no result', 'ideas/dip' in inp['exact'] and no_account(inp))
    flags = [proposal(n, 'later', flag) for n in ('two', 'one')]
    warnings = check('later', 'all', 200, 'daily', flags)
    expect('both copies retain rounding hold and no pointers',
           all('withhold' in row['action'] and no_account(row) for row in warnings.values()))
    n = CLOCK['later'][1]
    variants = [proposal('changed', 'later', altered(full)), proposal('empty', 'later', ('',)*n),
                proposal('novel', 'later', ('ETH',)*20 + ('',)*(n-20)),
                proposal('related', 'later', ('ETH',)*19 + ('',)*(n-19)),
                proposal('outside', 'later', ('ETH',)*18 + ('',)*(n-18))]
    rows = check('later', 'all', 200, 'continuation', variants)
    expect('one altered choice removes reference', not rows['changed']['exact'] and no_account(rows['changed']))
    expect('empty schedule withheld', 'empty' in rows['empty']['action'] and no_account(rows['empty']))
    expect('unmatched 19/20 pair gets shared review without an account',
           rows['novel']['review_group'] == rows['related']['review_group']
           and all(no_account(rows[k]) for k in ('novel', 'related')))
    expect('18/19 below the shared-review threshold',
           rows['outside']['review_group'] != rows['related']['review_group'] and no_account(rows['outside']))
    occupied = [i for i, s in enumerate(full) if s]
    assert len(occupied) == 937
    # 900/937 each against plurality, only 863/937 against each other.
    bridge = []
    for label, removed in [('left', set(occupied[:37])), ('right', set(occupied[-37:]))]:
        bridge.append(proposal(label, 'later', tuple('' if i in removed else s for i, s in enumerate(full))))
    joined = check('later', 'all', 200, 'continuation', bridge)
    expect('two nonmatching copies connected by a dated archive share review only',
           joined['left']['review_group'] == joined['right']['review_group']
           and all(no_account(row) and not row['exact'] and
                   any(r['other'] == 'plurality' and (r['shared'], r['union']) == (900, 937)
                       for r in row['related']) for row in joined.values()))
    partial = [b'\n'.join(p[0].splitlines()[:-1]) + b'\n']
    restart = [HEADER.encode() + b''.join(p[0].splitlines(keepends=True)[-596:])]
    for label, scope, fee, exit_rule, blobs in (
            ('partial calendar', 'all', 200, 'daily', partial),
            ('restart suffix', 'all', 200, 'continuation', restart),
            ('same name twice', 'all', 200, 'daily', p+p),
            ('historical name collision', 'all', 200, 'daily', [proposal('original', 'later', daily_only)]),
            ('unsupported charge', 'all', 201, 'daily', p),
            ('boolean charge', 'all', False, 'daily', p),
            ('unsupported exit', 'all', 200, 'other', p),
            ('unsupported scope', 'invalid', 200, 'continuation', p),
            ('blocked coin in proposal', 'blocked/zec', 200, 'daily', clones)):
        expect(label + ' rejected', rejected(lambda: lookup('later', scope, fee, exit_rule, blobs)))
    print(len(passed), 'checks passed')


if __name__ == '__main__':
    challenge(*import_released())
