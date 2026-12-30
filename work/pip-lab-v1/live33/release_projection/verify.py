"""Replay the pinned command, synthetic scanner and public status projection in isolation."""
import argparse
import ast
from copy import deepcopy
from itertools import combinations_with_replacement
import json
import math
from pathlib import Path
import re
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / 'operator/trial02'
V = runpy.run_path(str(HERE.parent / 'observability/verify.py'))
P = runpy.run_path(str(HERE / 'projection.py'))
A, M, check = V['C']['A'], V['M'], V['require']
T = 1000
SAFETY = 'Quote skipped after a failed safety check'
DEFER = 'Quote deferred · required Sniper chart check failed'
SERVER = '2c02a8e050b4a10fd824c50569b0397421badf42a6b4ecdc4eb710ecf21507db'
UI = '218b383814ee852b3bb0922158afa1de835d63c4200550e1ccecf277b0d07064'


def definitions(raw, env, names):
    body = [n for n in ast.parse(raw).body if (
        isinstance(n, ast.FunctionDef) and n.name in names or
        isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', None) in names)]
    check(len(body) == len(names), 'missing definition')
    exec(compile(ast.Module(body=body, type_ignores=[]), '<selected public definitions>', 'exec'), env)


def readers():
    raw = V['pinned'](SRC, 'core/quote_monitor.py', V['E']['VALIDATOR'])
    health = V['pinned'](SRC, 'core/health.py', V['E']['HEALTH'])
    validate, scanner = A['build'](raw, health, M)
    # Only simulate whether a profile is recognized. Never construct or read an account.
    env = dict(__builtins__=A['BUILTINS'], AGENTS=M['ROLES'], math=math, re=re, QUOTE_TTL=60,
               MARKET='market', ORIGINAL='original', ROLE_NAMES={}, NAMES={}, LEGACY_ONLY=(),
               risk_profile=lambda _: object(), browser_limits=lambda _: {},
               public_summary=lambda _: None, public_followups=lambda _: None,
               token_links=lambda _: {}, market_screen=lambda _: {}, validated_monitor=validate)
    definitions(raw, env, {'_time', 'summarize_quotes', 'timeout_detail'})
    definitions(V['pinned'](SRC, 'dashboard/health.py', UI), env, {
        'COVERAGE', 'SUMMARY_SOURCES', 'TG_SOURCES', 'SNIPER_TRIGGERS',
        'market_strategy', 'roster_labels', 'legacy_roles', 'display_source', 'source_summary',
        'diagnostic', 'review_context'})
    definitions(V['pinned'](SRC, 'dashboard/server.py', SERVER), env, {
        '_STATUS', '_SOURCES', '_WORKER', '_SCAN', '_TOTALS', '_public', '_records',
        '_vote_path', '_scan', '_status'})

    # Execute the real CLI argument parser with inert imports and virtual state.
    output = []
    modules = {'dashboard.cli_monitor': SimpleNamespace(monitor=None),
               'dashboard.server': SimpleNamespace(dashboard_url=None),
               'core.health': SimpleNamespace(health=lambda state: scanner['health'](state, now=T))}
    cli = dict(__builtins__={'int': int, '__import__': lambda name, *args: modules[name]},
               print=output.append, argparse=argparse, json=json, STATE=M['Virtual'](),
               WALLET_COMMANDS=())
    definitions(V['pinned'](SRC, 'main.py', V['MAIN']), cli, {'main'})

    def command(status):
        records = V['E']['snapshot']('fresh')
        records['status.json'] = status
        for key in ('guardian.json', 'supervisor.json'):
            records[key]['at'] = T-1
        scanner['read'] = lambda path: records[path.name]
        output.clear()
        code = cli['main'](['health'])
        check(len(output) == 1, 'unexpected output')
        result = json.loads(output[0])
        check(code == int(not result['healthy']), 'command exit')
        return result

    return env, command


def status(env, rows, at=998, risk=False, review=None):
    scans = []
    for row in rows:
        done = type(row) is tuple
        scan = M['scan'](done, '' if done else row, at=at-3 if review is None else review,
                         votes=[], vetoes=[], approved=False, entered=False)
        if done:
            scan.update(quote_at=row[0], exit_quote_at=row[1], quote_check='Two-way quote checked')
        scans.append(scan)
    s = M['status'](scans, at=at, risk_outage=risk, feed_outages=int(not scans))
    for worker in s['workers'].values():
        worker.update(started_at=T-500, last_at=at-4, heartbeat=T-1)
    s['quote_monitor'] = env['summarize_quotes'](s)
    check(bool(s['quote_monitor']), 'synthetic publication')
    return s


def summaries(env, command, s):
    cli = command(s)
    public = env['_status'](s)
    check(all(not {'quote_at', 'exit_quote_at'} & row.keys() for row in public['scans']), 'leg leak')
    m = s['quote_monitor']
    scanner = dict(cycle=s['cycle'], at=s['at'], candidates=len(s['scans']),
                   quote_state=cli['jupiter_quote_state'],
                   remaining=m['fresh_until']-T if m['complete'] else None,
                   **{k: m[k] for k in P['COUNTS']})
    poll = dict(cycle=public['cycle'], at=public['at'], candidates=len(public['scans']),
                safety=sum(row.get('quote_status') == SAFETY for row in public['scans']),
                quote_monitor=public.get('quote_monitor'))
    return scanner, poll, cli


def compare(s, p, expected, **options):
    args = dict(checked_at=T, same_run=True) | options
    result = P['compare'](s, p, **args)
    check(result == expected, f'expected {expected}, received {result}')
    return result


GOOD = (970, 971)
FAIL = 'exit quote timed out'
MIX = [GOOD, SAFETY, FAIL]


def scenarios():
    yield 'mixed', MIX, 998, False, 'recent', 'match'
    yield 'risk_blocked', MIX, 998, True, 'recent', 'match'
    yield 'one_still_valid', [(939, 940), GOOD], 998, False, 'recent', 'match'
    yield 'expires_now', [(940, 952)], 998, False, 'recent', 'match'
    yield 'expired', [(939.875, 940.875)], 998, False, 'expired', 'match'
    yield 'all_safety', [SAFETY], 998, False, 'safety_skipped', 'match'
    yield 'earlier_display', [DEFER], 900, False, 'skipped', 'earlier'
    yield 'stale_publication', [(849, 850)], 860, False, 'stale', 'earlier'
    yield 'empty', [], 998, False, 'no_candidates', 'match'
    yield 'failed_and_skipped', [FAIL, DEFER], 998, False, 'failed', 'match'
    yield 'mixed_skips', [DEFER, SAFETY], 998, False, 'skipped', 'match'
    yield 'six', MIX + [DEFER, (939, 940), FAIL], 998, False, 'recent', 'match'
    for delay in (95, 95.125, 135, 135.125):
        yield f'age_{delay}', [DEFER], T-delay, False, ('skipped' if delay <= 135 else 'stale'), (
            'match' if delay <= 95 else 'earlier')


def test_contradictions(env, command):
    base = status(env, MIX)
    cases = []
    for update in (dict(failed=2), dict(skipped=2, requested=1, failed=0),
                   dict(complete=True), dict(at=998.0), dict(fresh_until=1031), dict(cycle=9)):
        s = deepcopy(base)
        s['quote_monitor'].update(update)
        cases.append(s)
    for idx, update in ((0, dict(exit_quote_at=969)), (0, dict(exit_quote_at=982.125)),
                        (1, dict(quote_at=968))):
        s = deepcopy(base)
        s['scans'][idx].update(update)
        cases.append(s)
    for s in cases:
        sc, poll, _ = summaries(env, command, s)
        check(sc['quote_state'] == 'invalid' and poll['quote_monitor'] is None, 'monitor suppression')
        compare(sc, poll, 'invalid')
    for hidden in ('dropped_row', 'no_profile'):
        s = deepcopy(base)
        profile = env['risk_profile']
        try:
            if hidden == 'dropped_row':
                del s['scans'][0]['votes']
            else:
                env['risk_profile'] = lambda _: None
            projected, poll, _ = summaries(env, command, s)
        finally:
            env['risk_profile'] = profile
        check(poll['quote_monitor'] is None and projected['quote_state'] == 'recent', 'hidden rows')
        compare(projected, poll, 'unavailable')
    return len(cases) + 2


def test_comparison(env, command):
    sc, poll, _ = summaries(env, command, status(env, MIX))
    baseline = deepcopy((sc, poll))
    count = 0
    for args in (dict(remaining=None), dict(remaining=float('nan')), dict(at=float('inf')),
                 dict(remaining=True), dict(remaining=59), dict(quote_state='expired'),
                 dict(failed=False), dict(candidates=7), dict(cycle=2**53),
                 dict(quote_state=[]), dict(unexpected='field'), dict(remaining=-.125)):
        compare(sc | args, poll, 'invalid')
        count += 1
    m = poll['quote_monitor']
    for args in (dict(fresh_until=0), dict(fresh_until=1059), dict(cycle=True), dict(at=998.0),
                 dict(fresh_until=float('inf')), dict(complete=1.0), dict(skipped=-1),
                 dict(extra=0), dict(requested=3)):
        compare(sc, poll | dict(quote_monitor=m | args), 'invalid')
        count += 1
    for args in (dict(fresh_until=1029), dict(fresh_until=1031),
                 dict(skipped=1, requested=2, complete=2, failed=0)):
        compare(sc, poll | dict(quote_monitor=m | args), 'mismatch')
        count += 1
    for cycle, at, result in ((7, 997, 'earlier'), (9, 999, 'retry'), (8, 997, 'mismatch'),
                              (7, 999, 'invalid'), (9, 997, 'invalid')):
        record = dict(cycle=cycle, at=at)
        compare(sc, poll | record | dict(quote_monitor=m | record), result)
        count += 1
    compare(sc, poll, 'earlier', dashboard_current=False)
    compare(sc, poll, 'unavailable', same_run=False)
    compare(sc, poll, 'invalid', same_run=1)
    compare(sc, poll | dict(quote_monitor=None), 'unavailable')
    compare(sc | dict(quote_state='pending'), poll, 'unavailable')
    compare(sc | dict(remaining=29.999), poll, 'mismatch')
    check((sc, poll) == baseline, 'inputs changed')
    sc, poll, _ = summaries(env, command, status(env, [SAFETY]))
    compare(sc, poll | dict(safety=0), 'mismatch')
    compare(sc, poll | dict(safety=True), 'invalid')
    del poll['safety']
    compare(sc, poll, 'counts_only')
    return count + 9


def batch_combinations(env, command):
    """One representative of every composition through six rows, independent of order."""
    expired = (939, 940)
    kinds = (SAFETY, DEFER, FAIL, GOOD, expired)
    seen = 0
    for size in range(7):
        for rows in combinations_with_replacement(kinds, size):
            sc, poll, cli = summaries(env, command, status(env, rows))
            done = rows.count(GOOD) + rows.count(expired)
            skipped = rows.count(SAFETY) + rows.count(DEFER)
            failed = rows.count(FAIL)
            counts = [skipped, done + failed, failed, done]
            check([sc[k] for k in P['COUNTS']] == counts, 'independent counts')
            left = 30 if GOOD in rows else -1 if expired in rows else None
            expected = ('recent' if GOOD in rows else 'expired' if done else 'failed' if failed
                        else 'skipped' if DEFER in rows else 'safety_skipped' if size else 'no_candidates')
            check(sc['quote_state'] == expected and sc['remaining'] == left, 'independent clock')
            check(cli['jupiter_recent_quotes'] is (GOOD in rows), 'independent pair state')
            compare(sc, poll, 'match')
            seen += 1
    check(seen == 462, 'incomplete composition coverage')
    return seen


def result():
    raw = (SRC/'dashboard/web/app.js').read_text(encoding='utf-8')
    js_source = (HERE/'critic/Frontend.txt').read_text(encoding='utf-8')
    check(js_source.strip() in raw, 'independent browser functions changed')
    env, command = readers()
    rows = {}
    for name, inputs, at, risk, state, expected in scenarios():
        review = {'stale_publication': 859, 'earlier_display': 899}.get(name)
        s = status(env, inputs, at, risk, review)
        sc, poll, health = summaries(env, command, s)
        check(sc['quote_state'] == state, name)
        check(health['jupiter_recent_quotes'] is (state == 'recent'), 'quote flag')
        if name in ('mixed', 'risk_blocked'):
            check(health['healthy'] is (not risk), 'aggregate health')
        verdict = compare(sc, poll, expected)
        rows[name] = dict(scanner=sc, poll=poll, comparison=verdict,
                          scanner_healthy=health['healthy'], exit_code=int(not health['healthy']))
    # Compare each shared example with independent JavaScript projections in documented order.
    js = json.loads((HERE/'critic/Result.json').read_bytes())['results']
    for key, frontend in zip(list(rows)[:9], js[:9], strict=True):
        row = rows[key]
        check(frontend[2] == row['scanner']['complete'], 'independent historical counts')
        check((frontend[1] == 'Earlier scan') == (row['comparison'] == 'earlier'), 'display age')
        row['frontend_label'] = frontend[1]
    return dict(records=rows, composition_cases=batch_combinations(env, command),
                rejected_or_hidden=test_contradictions(env, command),
                comparison_checks=test_comparison(env, command))


if __name__ == '__main__':
    output = result()
    check(output == json.loads((HERE/'Result.json').read_bytes()), 'saved result differs')
    print(len(output['records']), 'projections,', output['composition_cases'], 'batch compositions,',
          output['rejected_or_hidden'],
          'rejection and masking cases,', output['comparison_checks'], 'comparison checks passed')
