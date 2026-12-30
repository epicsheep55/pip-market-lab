"""Exercise only the discovery rotation and its pure dependencies, without importing the app."""
import ast
from dataclasses import dataclass
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5] / 'outputs/crypto_consensus'
NOW = 10_000
PARTS = {
    'core/models.py': 'MAX_AGE',
    'agents/common.py': 'number fresh',
    'agents/proof.py': 'count',
    'agents/market.py': 'turnover_multiple',
    'data/review_memory.py': ('HARD_SECONDS SOFT_SECONDS CREATOR_SECONDS OFF_BAND_SECONDS '
                              'ROUTE_SECONDS _HOLD _same_market _outside_band directional_counts '
                              'measured_surge LastReview Key'),
    'data/feeds.py': ('_count _rank _watch_snapshot _active_total _active_pool _entry_hint '
                      '_directional _flow_lead _warming_lead _rotate'),
}


def require(test, why):
    if not test:
        raise ValueError('PIP-466 rotation mismatch: ' + why)


def load():
    nodes, digests = [], {}
    for name, fields in PARTS.items():
        src = (ROOT / name).read_text(encoding='utf-8-sig')
        index = {}
        for item in ast.parse(src).body:
            if isinstance(item, (ast.ClassDef, ast.FunctionDef)):
                index[item.name] = item
            if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
                index[item.targets[0].id] = item
        chosen = [index[key] for key in fields.split()]
        digests[name] = hashlib.sha256(ast.dump(ast.Module(chosen, [])).encode()).hexdigest()
        nodes.extend(chosen)
    namespace = dict(__name__=__name__, Decimal=Decimal, localcontext=localcontext,
                     Candidate=SimpleNamespace, dataclass=dataclass,
                     SKIP=frozenset(), USDC='synthetic', WSOL='alternate',
                     mint_address=lambda key: bool(key),
                     canonical_pump_address=lambda c: c.canonical)
    exec(compile(ast.Module(nodes, []), '<rotation fragments>', 'exec', dont_inherit=True), namespace)
    return namespace, digests


def sample(i, *, newer=True, surge=True, canonical=True, thin=False):
    return SimpleNamespace(
        source='live', mint=f'm{i}', pair=f'p{i}', dex_id='pumpswap', quote_mint='synthetic',
        observed_at=NOW - (1 if newer else 60), price=1, age_minutes=90,
        liquidity_usd=15_000 if thin else 60_000, volume_5m=1800,
        volume_1h=20_000, buys_5m=16, sells_5m=9, change_5m=3,
        volume_windows=3, volume_median_5m=1200 if surge else 1400, canonical=canonical)


def key(c):
    return c.mint, c.pair


def build():
    require(sys.version_info[:2] == (3, 12), 'interpreter')
    ops, digests = load()

    def case(*, newer=True, surge=True, hint=True, shortfall=True, n=3,
             prior_count=1, retry_count=0, thin=False, all_recent=False):
        target = sample(0, newer=newer, surge=surge, canonical=hint)
        pool = [target] + [sample(i, surge=False) for i in (1, 2, 3)]
        if thin:
            pool.append(sample(4, thin=True))
        count = 4 if all_recent else prior_count
        history = {
            key(c): ops['LastReview'](at=NOW-45+i*5, reason='three missing signals',
                                     price=1, volume=1800, liquidity=60_000, venue='pumpswap',
                                     quote_mint='synthetic', repeated=True, observed_at=NOW-60,
                                     flow_shortfall=shortfall)
            for i, c in enumerate(pool[:count])}
        rechecks = tuple(key(c) for c in pool[:retry_count])
        require(all(history[key(c)].penalty(c, NOW) == 1 for c in pool[:count]), 'prior penalty')
        require(ops['measured_surge'](target) is surge, 'surge')
        require(ops['_flow_lead'](target, NOW) is surge, 'flow')
        require(ops['_entry_hint'](target, NOW) is hint, 'entry hint')
        if thin:
            require(not ops['_rank'](pool[-1])[0], 'liquidity control')
        saved = dict(history)
        retained, reported = ops['_rotate'](pool, n, history, rechecks, NOW, funded_search=True)
        require(history == saved, 'history mutation')
        if all_recent:
            require(retained == [target], 'oldest equally penalized pool')
        if retry_count == 2:
            require(pool[0] in retained and pool[1] not in retained, 'one reserved recheck')
        if thin:
            require(pool[-1] not in retained, 'thin removed with a penalized repeat')
        return [len(pool), len(retained), reported, len(pool)-len(retained), int(target in retained)]

    experiments = {
        'newer_surge': ({}, [4, 4, 0, 0, 1]),
        'newer_surge_with_other_penalty': ({'prior_count': 2}, [4, 3, 1, 1, 1]),
        'same_timestamp_surge': ({'newer': False}, [4, 3, 1, 1, 0]),
        'newer_no_surge': ({'surge': False}, [4, 3, 1, 1, 0]),
        'newer_no_entry_hint': ({'hint': False}, [4, 3, 1, 1, 0]),
        'no_prior_shortfall': ({'shortfall': False}, [4, 3, 1, 1, 0]),
        'two_slots': ({'n': 2}, [4, 3, 1, 1, 0]),
        'first_recheck_reserved': ({'surge': False, 'prior_count': 2, 'retry_count': 2}, [4, 3, 1, 1, 1]),
        'all_recent_oldest_kept': ({'surge': False, 'all_recent': True}, [4, 1, 3, 3, 1]),
        'one_penalty_plus_thin': ({'surge': False, 'thin': True}, [5, 3, 1, 2, 0]),
    }
    cases = {}
    for name, (controls, expected) in experiments.items():
        actual = case(**controls)
        require(actual == expected, name)
        cases[name] = actual
    return dict(columns=['input', 'returned_before_shortlist', 'deferred_repeats', 'removed', 'target_returned'],
                synthetic=cases, source_ast_sha256=digests, fresh_sales=0)


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'Counts.json')
    print('PIP-466 verified ten isolated rotation cases.')
