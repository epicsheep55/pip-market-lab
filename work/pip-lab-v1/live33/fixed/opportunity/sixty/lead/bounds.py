"""Counts before nominal 60-cent assignment. No fresh observation, app import or collector."""
import ast
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from types import SimpleNamespace as Box


OP = Path(__file__).resolve().parents[3] / 'operator'


def pin(file, digest):
    raw = file.read_bytes()
    assert sha256(raw).hexdigest() == digest, file
    return raw


def same_size_labels():
    # Only the historical, account-free numeric tests. Do not run the original reader.
    lab = OP / 'trial02'
    pins = json.loads(pin(lab.with_suffix('.json'),
        'e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04'))
    source = ast.parse(pin(lab / 'agents/trade.py', pins['agents/trade.py']))
    common = ast.parse(pin(lab / 'agents/common.py', pins['agents/common.py']))
    reader = ast.parse(pin(OP / 'study/release.py',
        '4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897'))
    def function(tree, name):
        return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    plan = function(source, 'plan_and_limits')
    start = next(i for i, n in enumerate(plan.body) if ast.unparse(n).startswith('calm ='))
    end = next(i for i, n in enumerate(plan.body) if ast.unparse(n).startswith('target ='))
    assert end - start == 4
    code = compile(ast.Module([function(common, 'number'), *plan.body[start:end]], []),
                   '<numeric sizing predicates>', 'exec')
    market = function(reader, 'market').body[0].value
    terms = [t for t in market.values if isinstance(t, ast.Compare)]
    assert len(terms) == 3
    broad = compile(ast.Expression(ast.fix_missing_locations(ast.BoolOp(ast.And(), terms))),
                    '<prior trend bounds>', 'eval')
    low_40 = []
    for depth, btc, expected in [(49999, 0, 40), (50000, -3, 40), (49999, -3, 40),
                                 (50000, -2, 60), (100000, 0, 60)]:
        c = Box(liquidity_usd=depth, btc_change_pct=btc, sol_change_pct=0, volatility_pct=3,
                whale_wallets=None)
        env = dict(c=c)
        assert eval(broad, env)
        exec(code, env)
        assert Decimal(env['allocation']) * 800 == expected
        if expected == 40:
            low_40.append((depth < 50000, not env['calm']))
    # Two earlier 40-cent labels were on different screens. Their respective failure
    # reasons could be different or overlap. These alternatives never modify the data.
    possibilities = {tuple(map(sum, zip(*cases))) for cases in product(low_40, repeat=2)}
    assert possibilities == {(0,2), (1,1), (2,0), (1,2), (2,1), (2,2)}
    return sorted(possibilities)


def limits(selected, repeats, assigned, sufficient_refusals, unresolved, unknown_capacity):
    """Unknown capacity excludes known empties, known repeats and out-of-scope refill rows."""
    cells = (selected, repeats, assigned, sufficient_refusals, unresolved, unknown_capacity)
    if (not all(type(v) is int and v >= 0 for v in cells)
            or selected + unknown_capacity > 36
            or selected - repeats < (selected + 11) // 12
            or selected != repeats + assigned + sufficient_refusals + unresolved):
        raise ValueError('Counts do not partition the original sample')
    # Count missing evidence as an uncertainty bound only. Never alter assigned.
    return assigned, assigned + unresolved + unknown_capacity


def verify():
    plan = pin(OP / 'sixty/Plan.md',
        '700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860').decode('utf-8-sig')
    assert all(t in plan for t in ('12 original positions', 'up to three', '600,000', 'Zero assignments'))
    prior = json.loads(pin(OP / 'study/one/Detail.json',
        'a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f'))
    assert len(prior['screens']) == 12 and prior['halt'] is None
    rows, mix = {}, Counter()
    for row in prior['diagnostics']:
        key = row['position'], row['slot']
        assert key not in rows
        rows[key] = row
    opportunities = 0
    charts, observed_small = Counter(), []
    for p, screen in enumerate(prior['screens'], 1):
        h = screen['health']
        assert h['state'] == 'partial' and screen['position'] == h['position'] == p
        assert h['selected'] == h['ranked'] == 3 and h['invalid'] == h['expired'] == 0
        assert h['leads'] + h['watch_ids'] - h['priced'] == 3
        opportunities += h['priced'] - h['selected']
        for slot in (1,2,3):
            r = rows.pop((p, slot))
            reason, cents = r['reason'], r['target_8'] // 10000
            if r['chart_ready']:
                charts[reason] += 1
            assert r['target_8'] == cents * 10000 and cents in (40,60)
            assert r['macro_observed'] is (reason == 'assigned')
            if reason == 'repeat':
                assert not r['flags'] and not r['rug'] and cents == 40
                mix['repeat'] += 1
            elif reason == 'safety_refused':
                assert r['flags']['report'] and not r['flags']['safety'] and cents == 40
                if r['rug'] == ['largest_refused','lp_lock_refused']:
                    mix['measured'] += 1
                else:
                    assert r['rug'] == ['contract_refused']
                    mix['ambiguous'] += 1
            else:
                assert reason == 'assigned' and not r['rug']
                assert all(r['flags'][k] for k in ('macro','mint','safety','migration','recent_sale','report'))
                mix['observed_40' if cents == 40 else 'observed_60'] += 1
                if cents == 40:
                    observed_small.append(p)
    assert not rows and opportunities == 637
    assert mix == dict(repeat=28, measured=2, ambiguous=1, observed_40=2, observed_60=3)
    assert charts == dict(repeat=13, assigned=1) and observed_small == [4,10]
    distinct_first = sum(mix.values()) - mix['repeat']
    outside_bounds = [max(s['health']['priced'] for s in prior['screens']) - distinct_first, opportunities]
    assert outside_bounds == [52,637]
    # Prospective arithmetic examples, without opening any new observations.
    assert limits(0, 0, 0, 0, 0, 36) == (0,36)
    assert limits(0, 0, 0, 0, 0, 0) == (0,0)
    assert limits(10, 4, 1, 3, 2, 3) == (1,6)
    assert limits(36, 33, 0, 3, 0, 0) == (0,0)
    for bad in ((1,1,1,0,0,0), (36,0,0,0,36,1), (False,0,0,0,0,0), (1,2,0,0,-1,0),
                (36,34,0,2,0,0), (1,1,0,0,0,0)):
        try:
            limits(*bad)
        except ValueError:
            continue
        raise AssertionError('Invalid partition accepted')
    return dict(prior_mix=dict(mix), outside=opportunities, distinct_outside=outside_bounds,
                ready=dict(charts), size_failure_possibilities=same_size_labels(),
                prospective_capacity=[0,36], prospective_result=None)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
