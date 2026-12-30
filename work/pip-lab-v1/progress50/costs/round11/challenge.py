"""Run with Python 3.12 -B -I -S. No prices, scoring, new data files or inferred lists."""
from datetime import datetime, timedelta
from operator import setitem
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'preflight'))
import catalog


def stream(name, decisions, period='later'):
    start, n = {'early': (datetime(2024, 7, 8), 1528),
                'later': (datetime(2025, 8, 1), 2056)}[period]
    picks = dict(decisions)
    assert len(picks) == len(decisions) and all(0 <= i < n for i in picks)
    lines = ['rule,decision_utc,symbol']
    for i in range(n):
        t = start + timedelta(hours=6*i)
        lines.append(f"{name},{t:%Y-%m-%dT%H:%MZ},{picks.get(i, '')}")
    return ('\n'.join(lines)+'\n').encode('ascii')


def report(db, *streams, scope='all', fee=200):
    return catalog.analyse(db, catalog.combine(db, streams), scope, fee)


def rejected(f):
    try:
        f()
    except AssertionError:
        return True
    return False


def immutable(change):
    try:
        change()
    except (AttributeError, TypeError):
        return True
    return False


def check(label, condition):
    assert condition, label
    print('PASS', label)
    checks.append(label)


def relations(row):
    return {(r['other'], r['shared'], r['union'], r['identical']) for r in row['related']}


checks = []


def challenge():
    db = catalog.build('later')
    early = catalog.build('early')
    original = db['picks']['original']
    original_a = stream('alias_a', original)
    original_b = stream('alias_b', original)
    pair = report(db, original_b, original_a)
    a, b = pair['alias_a'], pair['alias_b']
    check('renamed historical list retains prior charge and reference',
          a['recorded'] == ['original'] and a['references'] == ['Accounts.csv']
          and a['action'].startswith('compare frozen terms') and a['picks'] == 1155)
    check('all historical neighbors retained',
          relations(a) == {('original', 1155, 1155, True), ('costs/range_room', 1144, 1155, False)})
    check('identical proposals share a keeper across streams',
          a['keeper'] is None and b['keeper'] == 'alias_a' and b['fingerprint'] == a['fingerprint']
          and relations(b) == relations(a) | {('alias_a', 1155, 1155, True)})
    check('stream order does not select the keeper', pair == report(db, original_a, original_b))
    check('prior name clash rejected', rejected(lambda: catalog.combine(db, [stream('original', original)])))
    check('cross-stream name clash rejected', rejected(lambda: catalog.combine(db, [original_a, original_a])))
    check('wrong period rejected during parsing', rejected(lambda: catalog.combine(early, [original_a])))
    check('duplicated calendar instant rejected',
          rejected(lambda: catalog.combine(db, [original_a.replace(b'T06:00Z', b'T00:00Z', 1)])))
    empty = report(db, stream('empty', []), stream('zero', []))
    check('empty proposals both held', all(x['action'] == 'hold empty proposal' and not x['related']
          and not x['recorded'] for x in empty.values()))

    base = [(i, 'ETH') for i in range(20)]
    proposals = [stream('a', base), stream('b', base[:19]), stream('c', base[:18]),
                 stream('d', base[:19]+[(19, 'BTC')]), stream('e', base)]
    result = report(db, *reversed(proposals))
    check('exact 19/20 flagged', relations(result['b']) == {('a', 19, 20, False)})
    check('18/19 and 18/20 below threshold', not relations(result['c']))
    check('one altered symbol makes 19/21 against a and 19/20 against b',
          not result['d']['exact'] and relations(result['d']) == {('b', 19, 20, False)})
    check('both exact and near proposal matches retained',
          relations(result['e']) == {('a', 20, 20, True), ('b', 19, 20, False)})
    blocked = stream('limited', db['picks']['blocked/zec'])
    limited = report(db, blocked, scope='blocked/zec')['limited']
    check('matching purchase restriction and charge',
          limited['recorded'] == ['blocked/zec'] and limited['references'] == ['support/Limited-accounts.csv'])
    unpriced = report(db, blocked, scope='blocked/zec', fee=310)['limited']
    check('same schedule unavailable at another charge', not unpriced['recorded']
          and not unpriced['references'] and unpriced['matching_scope'] == ['blocked/zec']
          and unpriced['action'].startswith('reuse scheduled picks only'))
    different = report(db, blocked)['limited']
    check('same schedule different constraints', 'blocked/zec' in different['exact']
          and not different['matching_scope'] and not different['recorded']
          and different['action'].startswith('different market constraints'))
    check('blocked symbol rejected', rejected(lambda: report(db, stream('bad', [(0, 'ZEC')]), scope='blocked/zec')))
    check('unknown scope rejected', rejected(lambda: report(db, original_a, scope='unrecognized')))
    check('unsupported charge rejected', rejected(lambda: report(db, original_a, fee=201)))
    check('false is not a zero charge', rejected(lambda: report(db, original_a, fee=False)))
    earlier = stream('copy', early['picks']['ideas/dip'], 'early')
    input_only = report(early, earlier)['copy']
    check('earlier input-only copy has no account', input_only['matching_scope'] == ['ideas/dip']
          and not input_only['recorded'] and not input_only['references']
          and input_only['action'].startswith('reuse scheduled picks only'))

    flagged = db['picks']['robustness/peer_drop']
    f = report(db, stream('second', flagged), stream('first', flagged))
    first, second = f['first'], f['second']
    check('prior rounding warning holds first copy', 'withhold' in first['action']
          and first['picks'] == 708 and first['matching_scope'] == ['robustness/peer_drop'])
    check('second copy links to held keeper', second['keeper'] == 'first'
          and second['matching_scope'] == first['matching_scope'] and second['fingerprint'] == first['fingerprint'])
    check('rounding hold repeated explicitly on second copy', second['action'] == first['action'])
    check('historical flagged list uses all assets and cannot enter a blocked scope',
          {s for i, s in flagged} == catalog.ASSETS
          and rejected(lambda: report(db, stream('first', flagged), scope='blocked/zec')))
    # A toy record of ETH picks tests warning priority under a compatible alternate scope.
    # No actual missing or removed historical schedules are approximated here.
    toy_picks = frozenset(base)
    toy = dict(period='later', picks={catalog.FLAG: toy_picks}, registry={
        catalog.FLAG: dict(scope='all', fingerprint=catalog.signature(toy_picks, 'later'), fees={})})
    warnings = report(toy, stream('second', base), stream('first', base), scope='blocked/zec')
    check('toy cross-scope warning holds both copies despite different constraints',
          all(x['exact'] == [catalog.FLAG] and not x['matching_scope'] and not x['recorded']
              and x['action'] == first['action'] for x in warnings.values()))
    # Only synthetic data are used for the cross-period regression.
    other_clock = stream('synthetic', base, 'early')
    check('earlier synthetic stream rejected on later clock', rejected(lambda: catalog.combine(db, [other_clock])))
    direct = catalog.read_batch(other_clock, 'early')
    merged = catalog.combine(early, [other_clock, stream('another', base[:19], 'early')])
    check('plain dictionary rejected even on matching clock',
          rejected(lambda: catalog.analyse(early, dict(direct), 'all', 200)))
    for origin, batch in [('read_batch', direct), ('combine', merged)]:
        check(origin + ' accepted on matching clock',
              catalog.analyse(early, batch, 'all', 200)['synthetic']['picks'] == 20)
        check(origin + ' rejected at analysis on wrong clock',
              rejected(lambda: catalog.analyse(db, batch, 'all', 200)))
        check(origin + ' period is fixed',
              immutable(lambda: setattr(batch, 'period', 'later')) and batch.period == 'early')
        check(origin + ' schedule mapping is fixed',
              immutable(lambda: setattr(batch, 'schedules', {}))
              and immutable(lambda: setitem(batch, 'synthetic', frozenset()))
              and immutable(lambda: setitem(batch.schedules, 'synthetic', frozenset())))
        check(origin + ' picks are fixed',
              immutable(lambda: batch['synthetic'].add((20, 'BTC')))
              and batch['synthetic'] == frozenset(base))
    print(len(checks), 'checks passed.')


if __name__ == '__main__':
    challenge()
