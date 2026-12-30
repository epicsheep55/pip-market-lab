"""Offline comparison of two health readers, CLI JSON and built-in research replies."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
C = runpy.run_path(str(HERE / 'critic/check.py'))
E, M, T, require = (C[k] for k in ('E', 'M', 'T', 'require'))
TRIAL = '884c5a65f35f194ef762d41f5e0d46850ca1688e39bb451aeae2cdc9137d0dbb'
MAIN = '844fcba2ecc344a1270e9160d80838f66257bc143cc15e937452853ee7ebfb0e'
BRIDGE = '38369f407517c5a8d88e7969922ff912da2283d6366ee8655a4c8e52b5ea35d2'
MONITOR = '1536154ad424a7ce70400c4e35d1201d4a2130e467d847cb84158d37126b9d6a'
REPORT = '4bfa2fec01dc16dbb8921650e20aabc14c81b92036fe29966f6d9c10bc57d066'
UNKNOWN = 'Quote status unavailable.'
WORDS = {
    'recent': 'At least one checked pair was within 60 seconds at the check.',
    'expired': 'All checked pairs have expired.',
    'failed': 'Quote checks returned no complete pair.',
    'skipped': 'No quote check was requested.',
    'safety_skipped': 'Safety checks blocked all quote requests.',
    'no_candidates': 'No candidates to check.',
    'pending': 'Waiting for a current scanner report.',
    'stale': 'The scanner report is out of date.',
    'invalid': 'Quote details could not be verified.',
    'legacy_recent': 'Earlier format reported a two-way check. Pair timing unavailable.',
    'legacy_unverified': 'Earlier format supplied no verifiable quote timing.',
}


def explain(view):
    """Proposed optional text for interactive use only. Never echo arbitrary labels."""
    if type(view) is not dict:
        return UNKNOWN
    state = view.get('jupiter_quote_state')
    if type(state) is not str or state not in WORDS:
        return UNKNOWN
    if view.get('jupiter_recent_quotes') is not (state in ('recent', 'legacy_recent')):
        return UNKNOWN
    return WORDS[state]


def pinned(root, name, digest):
    raw = (root / name).read_bytes()
    require(sha256(raw).hexdigest() == digest, 'source changed ' + name)
    return raw


def cli_function(raw):
    # Execute only the health output branch with the public reader injected.
    # No app import, settings, files from a scanner, worker process or network.
    (branch,) = [n for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.If)
                 and ast.unparse(n.test) == "cmd == 'health'"]
    require(ast.unparse(branch.body[0]) == 'from core.health import health', 'reader import')
    fragment = ast.parse('def cli(health, STATE, print): pass')
    fragment.body[0].body = branch.body[1:]
    env = {'json': json, '__builtins__': {}}
    exec(compile(fragment, '<CLI output only>', 'exec'), env)
    return env['cli']


def test_display_clocks(root):
    """Read the three expressions from the terminal and snapshot without loading a UI."""
    def expression(raw, label):
        (node,) = [n for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.Assign)
                   and any(isinstance(k, ast.Name) and k.id == label for k in n.targets)]
        return compile(ast.Expression(node.value), '<age predicate only>', 'eval')
    terminal = expression(pinned(root, 'dashboard/cli_monitor.py', MONITOR), 'late')
    report = pinned(root, 'dashboard/report.py', REPORT)
    bound, overdue = expression(report, 'max_age'), expression(report, 'worker_stale')
    browser = (root/'dashboard/web/app.js').read_text(encoding='utf-8')
    require('fresh(statusData.at,interval+65)' in browser and "'Earlier scan'" in browser,
            'browser age check changed')
    env = dict(__builtins__={}, max=max, bool=bool, _num=lambda v, default: v, now=T,
               status={'interval': 30}, interval=30)
    env['max_age'] = eval(bound, env)
    for age in (60, 75, 76, 95, 96, 100, 110, 111, 135, 136):
        env.update(age=age, stamp=T-age)
        require(eval(terminal, env) is (age > 75), 'terminal threshold')
        require(eval(overdue, env) is (age > 110), 'snapshot threshold')


def samples():
    yield from C['records']()
    for age in (75, 76, 95, 96, 110, 111, 135):
        _, sample, _, _, _, _ = next(row for row in C['records']() if row[0] == 'no_request_100')
        s = sample['status.json']
        s['quote_monitor']['at'] = s['at'] = T-age
        s['scans'][0]['at'] = T-age-1
        for worker in s['workers'].values():
            worker['last_at'] = T-age-2
        # Votes precede publication by two seconds. They expire first.
        yield f'no_request_{age}', sample, T, 'skipped', age + 2 <= 135, age + 2 <= 135
    for mark, name, expected in [('3/5 USD marks · two-way quote', 'legacy', 'legacy_recent'),
                                 ('3/5 USD marks', 'no_legacy_proof', 'legacy_unverified')]:
        sample = E['snapshot']('skipped')
        s = sample['status.json']
        del s['quote_monitor']
        for field in ('quote_status', 'quote_coverage'):
            del s['scans'][0][field]
        s['sources']['Jupiter'] = mark
        yield name, sample, T, expected, True, True
    sample = E['snapshot']('original')
    yield 'exactly_60', sample, T, 'recent', True, True
    sample['status.json']['quote_monitor']['cycle'] += 1
    yield 'mismatched_monitor', sample, T, 'invalid', True, True
    sample = E['snapshot']('fresh')
    sample['status.json']['risk_outage'] = True
    yield 'pair_during_risk_outage', sample, T, 'recent', False, False
    sample = E['snapshot']('fresh')
    sample['status.json']['sources']['Jupiter'] = '0/5 USD marks'
    yield 'pair_without_marks', sample, T, 'recent', True, True


def compare(edition, expected):
    root = HERE.parent / 'operator' / edition
    test_display_clocks(root)
    cli = cli_function(pinned(root, 'main.py', MAIN))
    bridge = ast.parse(pinned(root, 'codex_research.py', BRIDGE))
    frozen = ast.parse((C['PUB']['BRIDGE']['BASE'] / 'BridgeBaseline.txt').read_bytes())
    def methods(tree):
        return [ast.dump(n) for n in tree.body if getattr(n, 'name', '') in ('Bridge', 'call', 'error')]
    require(methods(bridge) == methods(frozen), 'connector differs from test double')
    health = pinned(root, 'core/health.py', expected)
    monitor = pinned(root, 'core/quote_monitor.py', E['VALIDATOR'])
    env = C['A']['build'](monitor, health, M)[1]
    table = {}
    for key, sample, at, state, was, now in samples():
        env['read'] = lambda path: sample[path.name]
        def observe():
            return env['health'](M['Virtual'](), now=at)
        view = observe()
        printed = []
        status = cli(lambda _: observe(), object(), printed.append)
        _, payload = C['PUB']['serialize'](observe)
        require(len(printed) == 1 and json.loads(printed[0]) == view == payload, 'transport ' + key)
        require(status == int(not view['healthy']), 'exit code ' + key)
        if edition == 'trial01' and key == 'restarting':
            state = 'legacy_unverified'
        require(view['healthy'] is (was if edition == 'trial01' else now), 'health ' + key)
        require(view['jupiter_quote_state'] == state and explain(payload) == WORDS[state], key)
        table[key] = [state, view['jupiter_recent_prices'], view['jupiter_recent_quotes'], status]
    return table


def result():
    require(C['verify']() == 11, 'independent replay')
    before, after = compare('trial01', TRIAL), compare('staged', E['HEALTH'])
    changed = {k: before[k] for k in before if before[k] != after[k]}
    require(set(changed) == {'new_first_return', 'same_first_return', 'restarting'}, 'unexpected drift')
    require(set(item[0] for item in after.values()) == set(WORDS), 'missing state')
    require(after['no_request_100'][1:] == after['expired'][1:] == [True, False, 0], 'collision')
    require(after['pair_without_marks'][1:] == [False, True, 0], 'marks independent of pair')
    require(after['pair_during_risk_outage'][1:] == [True, True, 1], 'health independent of pair')
    for missing in (None, {}, {'jupiter_recent_quotes': False}, {'jupiter_recent_quotes': True},
                    {'jupiter_quote_state': 'recent', 'jupiter_recent_quotes': False},
                    {'jupiter_quote_state': 'stale', 'jupiter_recent_quotes': True},
                    {'jupiter_quote_state': []}, {'jupiter_quote_state': 'unexpected'}):
        require(explain(missing) == UNKNOWN, 'unguarded message')
    return {'columns': ['state', 'recent_prices', 'recent_quotes', 'command_exit'],
            'staged': after, 'trial01_differences': changed, 'proposed_text': WORDS}


if __name__ == '__main__':
    observed = result()
    require(observed == json.loads((HERE / 'Result.json').read_bytes()), 'saved results differ')
    print(len(observed['staged']), 'snapshots per release,', len(WORDS), 'states and 8 fallback checks passed')
