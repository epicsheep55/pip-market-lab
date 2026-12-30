"""Controlled scheduling histories using the exact staged watch-only policy."""
from __future__ import annotations

import ast
from contextlib import contextmanager
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace as Box


FIXED = Path(__file__).resolve().parents[3]
STAGE = FIXED / 'operator/trial03'
INSTALLED = FIXED.parent / 'operator/trial02'
START = 10_000
KEY = ('coin-0', 'pool-0')


def read(path, digest):
    b = path.read_bytes()
    assert sha256(b).hexdigest() == digest, path
    return b


def compare_source():
    stage = json.loads(read(STAGE.with_suffix('.json'),
        '0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6'))
    installed = json.loads(read(INSTALLED.parent / 'installed.json',
        'be10f8727ba692b7e2cc0cd337808e49437b19e39f19127da7fdbd4020b8e6c0'))
    baseline = json.loads(read(INSTALLED.with_suffix('.json'), installed['manifest']))
    paths = ('core/__init__.py', 'agents/__init__.py', 'data/__init__.py',
             'core/limits.py', 'core/models.py', 'agents/common.py', 'agents/market.py',
             'agents/risk.py', 'agents/proof.py', 'data/issuer_status.py',
             'data/review_memory.py', 'data/creator.py', 'data/feeds.py')
    for filename in paths:
        assert read(STAGE / filename, stage[filename]) == read(INSTALLED / filename, baseline[filename])
    # Compare only the relevant plumbing. The whole pipeline differs across trials.
    def assignments(text):
        markers = ('feeds.funded_search =', 'feeds.prior_reviews =', 'self.reviews =',
                   'remember(self.reviews,', 'roster = MARKET if', 'market = self.watching')
        return sorted(ast.dump(n) for n in ast.walk(ast.parse(text))
                      if isinstance(n, (ast.Assign, ast.Expr)) and ast.unparse(n).startswith(markers))
    staged = assignments(read(STAGE / 'core/pipeline.py', stage['core/pipeline.py']))
    previous = assignments(read(INSTALLED / 'core/pipeline.py', baseline['core/pipeline.py']))
    assert len(staged) >= 7 and staged == previous
    study = read(FIXED / 'opportunity/discovery/discover.py',
                 '97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c')
    assert b'f._shortlist(' in study and b'_rotate(' not in study and b'prior_reviews' not in study
    return read(STAGE / 'data/feeds.py', stage['data/feeds.py'])


@contextmanager
def policy():
    src = compare_source()
    # Pure imports only. No feed object, runtime state or real addresses.
    def selected():
        return {k: v for k, v in sys.modules.items() if k.split('.')[0] in ('core', 'agents', 'data')}
    before = selected()
    for k in before:
        del sys.modules[k]
    sys.path.insert(0, str(STAGE))
    try:
        from agents.common import fresh, number
        from agents.risk import rug_issues
        from core.models import AGENTS, Candidate, MAX_AGE
        from data.review_memory import LastReview, remember, directional_counts, measured_surge
        assert all(Path(m.__file__).resolve().is_relative_to(STAGE) for m in selected().values())
        names = {'_rotate', '_shortlist', '_rank', '_count', '_entry_hint', '_active_pool',
                 '_active_total', '_directional', '_flow_lead', '_warming_lead', '_watch_snapshot'}
        defs = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in names]
        assert len(names) == len(defs)
        # Synthetic active pools have <20 DEX transactions. Address and chart checks
        # are outside this branch. The independent tests cover real flow conditions.
        env = dict(Candidate=Candidate, LastReview=LastReview, AGENTS=AGENTS, remember=remember,
                   fresh=fresh, number=number, MAX_AGE=MAX_AGE, time=Box(time=lambda: START),
                   rug_issues=rug_issues, directional_counts=directional_counts, measured_surge=measured_surge,
                   SKIP=set(), USDC='cash', WSOL='wrapped', mint_address=bool)
        exec(compile(ast.Module(defs, type_ignores=[]), '<pinned staged ranking>', 'exec'), env)
        creator = ast.parse((STAGE / 'data/creator.py').read_bytes())
        parts = [node for node in creator.body if (
            isinstance(node, ast.FunctionDef) and node.name in ('creator_rechecks', 'claim_rechecks')
            or isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == '_RECHECK_COOLDOWN')]
        assert len(parts) == 3
        env['_states'] = {}
        exec(compile(ast.Module(parts, type_ignores=[]), '<pinned retry selection>', 'exec'), env)
        yield Box(**env)
    finally:
        sys.path.remove(str(STAGE))
        for k in selected():
            del sys.modules[k]
        sys.modules.update(before)


def pool(api, n, t):
    return [api.Candidate(f'coin-{i}', '', 1, t, pair=f'pool-{i}', quote_mint='cash',
                          dex_id='raydium', sells_5m=9, buys_5m=9, age_minutes=100,
                          volume_5m=3000 - i * 200, liquidity_usd=30000) for i in range(n)]


def review(api, history, row, t, *, bad):
    # Synthetic final ballot deliberately keeps unrelated repeat classes inactive.
    token = replace(row, audit_at=t, contract_safe=True, mint_disabled=True, freeze_disabled=True,
                    largest_pct=12 if bad else 8, top10_pct=30, lp_locked_pct=95 if bad else 100,
                    flow_at=t, sale_at=t, seller_wallets=1, creator='synthetic')
    assert bool(api.rug_issues(token, t)) is bad
    yes = {'VOLUME_ANALYST'} | (set() if bad else {'RUG_GUARD'})
    result = dict(event='skip', at=t, roster='flip12-v1', reference_only=True, source='live',
                  approved=False, entered=False, mint=token.mint, faults=[], evidence=asdict(token),
                  votes=[dict(agent=a, vote='YES' if a in yes else 'NO') for a in api.AGENTS],
                  vetoes=(['RUG_GUARD'] if bad else []) + ['MACRO_CHIEF'], yes=len(yes))
    api.remember(history, json.loads(json.dumps(result)), t)


def schedule(api, count, *, rotate=True, retry_at=None, clear_at=None, shortage_at=None, pending=False,
             maximum=12, shifted=False):
    history, seen, selected, actions = {}, {}, [], []
    # Simulate existing, unexpired queue entries. No creator calls or stored history.
    client = object()
    state = Box(prune=lambda: None, rechecks={}, backlog={}, origin_focus={}, retried={}, claimed={})
    api._states[client] = state
    for pos in range(1, maximum + 1):
        t = START + (pos-1) * 30
        api.time.time = lambda: t
        options = pool(api, 3 if pos == shortage_at else count, t)
        if shifted and pos > 1:
            options[0] = replace(options[0], price=2, volume_5m=10000, liquidity_usd=75000)
        # The full post-compatibility list is the input to _rotate.
        api.time.monotonic = lambda: t
        if pos == retry_at:
            state.rechecks[KEY] = (t+600, 2)
            if pending:
                state.backlog[KEY] = Box(interrupted=False)
        retries = api.creator_rechecks(client, foreground=True)
        if pos == retry_at:
            assert retries == (() if pending else (KEY,))
        current = history.get(KEY)
        penalty = current.penalty(options[0], t) if current else 0
        remaining, dropped = (api._rotate(options, 3, history, retries, t, seen,
                                           funded_search=False) if rotate else (options, 0))
        saved = seen.copy()
        chosen = api._shortlist(remaining, 3, pos, seen, rechecks=retries, funded_search=False)
        for mint, at in saved.items():
            seen.setdefault(mint, at)
        assert len(chosen) == 3
        if not pending:
            api.claim_rechecks(client, chosen)
            if pos == retry_at:
                assert state.retried[KEY] == (t+300, 2) and KEY not in state.rechecks
        if any(c.mint == KEY[0] for c in chosen):
            selected.append(pos)
            if rotate:
                bad = clear_at is None or pos < clear_at
                review(api, history, options[0], t, bad=bad)
                assert (KEY in history) is bad
        actions.append((penalty, dropped))
    return selected, actions


def verify():
    with policy() as api:
        baseline, _ = schedule(api, 4, rotate=False)
        three, _ = schedule(api, 3)
        four, actions = schedule(api, 4)
        shifted, _ = schedule(api, 4, shifted=True)
        reserved, _ = schedule(api, 4, retry_at=2)
        reserved_next, _ = schedule(api, 4, retry_at=2, maximum=13)
        pending, _ = schedule(api, 4, retry_at=2, pending=True)
        cleared, _ = schedule(api, 4, retry_at=2, clear_at=2)
        shortage, _ = schedule(api, 4, shortage_at=2)
        renewal, _ = schedule(api, 4, maximum=24)
        assert baseline == three == cleared == list(range(1, 13))
        assert four == shifted == [1, 12] and actions == [(0, 0)] + [(2, 1)]*10 + [(0, 0)]
        assert reserved == shortage == [1, 2]
        assert reserved_next == [1, 2, 13] and pending == four
        assert renewal == [1, 12, 23]
        return dict(memory_free=baseline, three=three, four=four, price_volume_depth_change=shifted,
                    protected_recheck_bad=reserved, protected_recheck_clear=cleared,
                    pending_creator=pending, resumed_rejection_13=reserved_next,
                    one_short_list=shortage, repeated_failures_24=renewal)


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
