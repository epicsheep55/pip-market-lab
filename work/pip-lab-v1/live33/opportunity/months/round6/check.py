"""Finite fixtures for _watch_due and _watch_quotes. Never import the scanner."""
import ast
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5] / 'outputs/crypto_consensus'
NOW = 10_000
TARGET = 'target'
PARTS = {
    'agents/proof.py': 'count',
    'data/review_memory.py': 'directional_counts',
    'data/feeds.py': ('WATCH_TTL WATCH_CAP WATCH_BATCH WATCH_INTERVAL _WatchedPool _rank '
                      '_watch_snapshot _active_total _active_pool _entry_hint _directional _flow_size '
                      '_watch_due _watch_quotes _warm_flow'),
}


def require(ok, why):
    if not ok:
        raise ValueError('PIP-466 watch mismatch: ' + why)


def load():
    loader = HERE.parent / 'round4/check.py'
    ops, hashes = runpy.run_path(str(loader))['load']()
    require(hashes == json.loads((loader.parent / 'Counts.json').read_text())['source_ast_sha256'],
            'shared context fragments')
    fragments = []
    for name, names in PARTS.items():
        body = ast.parse((ROOT / name).read_text(encoding='utf-8-sig')).body
        index = {}
        for node in body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                index[node.name] = node
            if isinstance(node, ast.ClassDef) and node.name == 'MarketFeeds':
                index.update({f.name: f for f in node.body if isinstance(f, ast.FunctionDef)})
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                index[node.targets[0].id] = node
        selected = [index[key] for key in names.split()]
        hashes['watch:' + name] = hashlib.sha256(ast.dump(ast.Module(selected, [])).encode()).hexdigest()
        fragments.extend(selected)
    clock = SimpleNamespace(at=NOW)
    ops.update(__name__=__name__, dataclass=dataclass, replace=replace, SKIP=frozenset(),
               USDC='synthetic', WSOL='other', mint_address=lambda s: bool(s),
               canonical_pump_address=lambda c: True, time=SimpleNamespace(time=lambda: clock.at),
               record_volume=lambda client, c, now: client.append(now))
    exec(compile(ast.Module(fragments, []), '<watch fragments>', 'exec', dont_inherit=True), ops)
    return ops, clock, hashes


def snapshot(mint, at, *, pair='original', kind='active'):
    quiet, weak = kind == 'quiet', kind == 'weak'
    return SimpleNamespace(mint=mint, source='live', pair=pair, dex_id='pumpswap',
                           quote_mint='synthetic', observed_at=at, price=1, age_minutes=120,
                           liquidity_usd=60_000, buys_5m=3 if quiet else 10 if weak else 15,
                           sells_5m=2 if quiet else 15 if weak else 10, volume_5m=200 if quiet else 2000,
                           volume_1h=18_000, change_5m=3)


def simulate(ops, clock, *, watching=True, warming=False, older=0, first='active', expired=False):
    choose, update = ops['_context_ids'], ops['_update_quiet']
    due, recheck = ops['_watch_due'], ops['_watch_quotes']
    baseline = tuple(f'base{i}' for i in range(29)) + (TARGET,)
    ctx = SimpleNamespace(baseline=baseline, leads=baseline[:-1]+('extra',))
    state = SimpleNamespace(_watched={}, reviewed={}, _watch_poll=None, client=[],
                            funded_search=True, search_sol_price=None)
    # Initialize a previous watch via the original admission helper.
    listed = NOW - (1440 if expired else 60)
    clock.at = listed
    if watching:
        if warming:
            ops['_warm_flow'](state, {TARGET: snapshot(TARGET, listed, kind='quiet')}, listed)
        else:
            recheck(state, {TARGET: snapshot(TARGET, listed)}, {}, set(), listed)
    clock.at = NOW
    initial = {TARGET: snapshot(TARGET, NOW, kind='quiet')}
    recheck(state, initial, {}, set(), NOW)
    quiet = update({}, ctx, initial, NOW)
    require(quiet == {TARGET: NOW} and (TARGET in state._watched) == watching, 'initial quiet')
    if watching:
        require(state._watched[TARGET].warming_only == warming, 'watch type')
    # Additional already watched names were checked earlier. Their older
    # timestamps consume the 30 available rechecks ahead of the target.
    for i in range(older):
        state._watched[f'peer{i}'] = ops['_WatchedPool'](
            ('original', 'pumpswap', 'synthetic'), NOW-120, NOW-60, NOW-60)
    first_request = first_candidate = first_context = None
    skipped = 0
    reject = 0
    for age in range(60, 421, 60):
        clock.at = NOW+age
        regular_ids = choose(ctx, set(), quiet, clock.at)
        watch_ids = due(state, set(regular_ids), set(), clock.at)
        regular = {}
        changed = first == 'changed_pair'
        if TARGET in regular_ids:
            first_context = age
            regular[TARGET] = snapshot(TARGET, clock.at, pair='different' if changed else 'original')
        require(not set(regular_ids).intersection(watch_ids), 'double request')
        if TARGET in regular or TARGET in watch_ids:
            first_request = first_request or age
        elif TARGET in state._watched:
            skipped += 1
        # Only the target affects the baseline. Return successful responses for all due peers.
        extra = {m: snapshot(m, clock.at) for m in watch_ids}
        if TARGET in extra and age == 60:
            if first == 'changed_pair':
                extra[TARGET] = snapshot(TARGET, clock.at, pair='different')
            elif first == 'echo':
                extra[TARGET] = snapshot(TARGET, NOW)
            elif first in ('quiet', 'weak'):
                extra[TARGET] = snapshot(TARGET, clock.at, kind=first)
        accepted = recheck(state, regular, extra, set(), clock.at)
        if TARGET in extra and TARGET not in accepted:
            reject += 1
        if changed and age == 60:
            require(TARGET not in state._watched and TARGET not in accepted, 'changed identity')
        if TARGET in accepted:
            require(state._watched[TARGET].listed_at == listed, 'watch cannot renew listing age')
            require(not state._watched[TARGET].warming_only, 'promoted warm recheck')
        # data/feeds.py merges accepted revisits immediately before updating quiet history.
        merged = regular | accepted
        quiet = update(quiet, ctx, merged, clock.at)
        if TARGET in merged:
            first_candidate = first_candidate or age
            require(TARGET not in quiet, 'merged activity clears quiet')
        elif age <= 300:
            require(quiet.get(TARGET) == NOW, 'unmerged watch never renews quiet flag')
        if first_context is not None:
            break
    return [first_request, first_candidate, first_context, skipped, reject]


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    ops, clock, hashes = load()
    fixtures = {
        'quiet_no_prior_watch': ({'watching': False}, [360, 360, 360, 0, 0]),
        'existing_watch': ({}, [60, 60, 120, 0, 0]),
        'existing_warming_only': ({'warming': True}, [60, 60, 120, 0, 0]),
        'regular_watch_weak_activity': ({'first': 'weak'}, [60, 60, 120, 0, 0]),
        'warming_only_weak_then_directional': ({'warming': True, 'first': 'weak'}, [60, 120, 180, 0, 1]),
        'changed_identity': ({'first': 'changed_pair'}, [60, 360, 360, 0, 1]),
        'same_timestamp_then_new': ({'first': 'echo'}, [60, 120, 180, 0, 1]),
        'quiet_then_active': ({'first': 'quiet'}, [60, 120, 180, 0, 1]),
        'one_unscheduled_gap': ({'older': 30}, [120, 120, 180, 1, 0]),
        'two_unscheduled_gaps': ({'older': 60}, [180, 180, 240, 2, 0]),
        'watch_expires_before_poll': ({'expired': True}, [360, 360, 360, 0, 0]),
    }
    counts = {}
    for name, (params, expected) in fixtures.items():
        result = simulate(ops, clock, **params)
        require(result == expected, name + ' ' + str(result))
        counts[name] = result
    return dict(synthetic=True, seconds_per_scan=60, fresh_sales=0,
                columns=['first_lookup_s','first_merged_after_quiet_s','first_context_s',
                         'unscheduled_while_watched','rechecks_not_merged'],
                cases=counts, source_ast_sha256=hashes)


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'Counts.json')
    print('PIP-466 verified eleven watch and context paths.')
