"""Isolated trial02 scheduling and aggregate attribution controls. No application imports."""
from __future__ import annotations
import ast
import contextvars
from dataclasses import asdict, dataclass, replace
from decimal import Decimal, localcontext
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'operator/trial02'
NOW = 10000


def parsed(path):
    return ast.parse((SOURCE/path).read_text(encoding='utf-8-sig'))


def name(n):
    if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
        return n.targets[0].id
    return getattr(n, 'name', '')


def load():
    nodes = []
    for path, fields in {
        'core/models.py': 'ROLE_NAMES AGENTS APPROVALS MAX_AGE MAX_SLIPPAGE_PCT Candidate',
        'agents/common.py': 'number fresh',
        'agents/market.py': 'ENTRY_READY entry_signal turnover_multiple',
        'agents/strength.py': 'MARKET ORIGINAL REQUIRED',
        'agents/proof.py': 'count',
        'agents/risk.py': 'MIN_AGE_MINUTES MIN_DEPTH MAX_SINGLE MAX_TOP10 MIN_LOCKED rug_issues',
        'data/issuer_status.py': ('OFF_CURVE PUMP_SHARING PUBLIC_SIGNATURES PUBLIC_DETAILS '
                                 'DEEP_SIGNATURE_LIMIT DEEP_DETAIL_LIMIT SIGNER_LIMITS'),
        'data/feeds.py': ('_count _rank _watch_snapshot _active_total _active_pool _entry_hint '
                          '_directional _flow_lead _warming_lead _flow_tier _flow_size _trade_room '
                          '_inspection_order _cost_hint _rotate rotate_weak_lead rotate_warned_lead '
                          'fee_room _lower_cost_pump _shortlist _RugBatch'),
        'core/pipeline.py': 'market_session',
    }.items():
        index = {name(n):n for n in parsed(path).body}
        nodes += [index[key] for key in fields.split()]
    nodes += [n for n in parsed('data/review_memory.py').body
              if not isinstance(n, (ast.Import,ast.ImportFrom)) and name(n) != 'load_history']
    owner, = [n for n in parsed('data/feeds.py').body if name(n) == 'MarketFeeds']
    batch, = [n for n in owner.body if name(n) == '_inspect_batch']
    nodes.append(batch)
    live, = [n for n in ast.walk(parsed('core/pipeline.py')) if name(n) == 'live_cycle']
    settings = ('feeds.funded_search', 'feeds.issuer_warnings', 'feeds.migration_priority',
                'self.reviews', 'feeds.prior_reviews')
    assignments = {ast.unparse(n.targets[0]):n for n in ast.walk(live) if isinstance(n,ast.Assign)}
    opts = ast.Module([assignments[k] for k in settings], [])
    body = ast.Module(nodes,[])
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom)) for tree in [body,opts] for n in ast.walk(tree))
    clock = Box(time=lambda:NOW)
    async def gather(*jobs):
        return [await j.job for j in jobs]
    def task(job):
        return Box(job=job, done=lambda:True)
    inert = Box(create_task=task, gather=gather, get_running_loop=lambda:clock,
                Event=lambda:Box(set=lambda:None))
    env = dict(__name__='__main__', dataclass=dataclass, Decimal=Decimal, localcontext=localcontext,
               re=re, USDC='direct', WSOL='wrapped', SKIP=set(), time=clock, asyncio=inert,
               _RUG_SCOPE=contextvars.ContextVar('synthetic'), mint_address=bool,
               canonical_pump_address=lambda c:True)
    exec(compile(body,'<trial02 selection>', 'exec'),env)
    digest = sha256((ast.dump(body)+ast.dump(opts)).encode()).hexdigest()
    return env,compile(opts,'<trial02 mode>', 'exec'),digest


def rows(ops):
    return [ops['Candidate'](f'm{i}', 'CASE', 1., NOW, pair=f'p{i}', dex_id='pumpswap',
                quote_mint=ops['USDC'], age_minutes=80+i, liquidity_usd=50_000,
                change_5m=3, buys_5m=16, sells_5m=8, volume_5m=5000-400*i,
                volume_1h=30_000, volume_windows=4,volume_median_5m=1200,
                closes=(.98,.99,1.)) for i in range(4)]


def memory(ops, token, mode, age, *, explicit):
    book = {}
    market_history = mode == 'market_only'
    for at in (NOW-age-30, NOW-age):
        # The unmatched control enters the normal fallback in unchanged trial02.
        note = 'RugCheck: ConnectTimeout' if explicit else 'RugCheck: invalid report'
        t = replace(token, observed_at=at, notes=(note,))
        r = dict(at=at, source='live', roster=ops['MARKET' if market_history else 'ORIGINAL'],
                 mint=t.mint, evidence=asdict(t), approved=False, entered=False, event='skip',
                 faults=[], reference_only=mode in ('reference','market_carry'), yes=1,
                 votes=[dict(agent=a,vote='YES' if a=='POSITION_SIZER' else 'NO') for a in ops['AGENTS']],
                 vetoes=['RUG_GUARD','MACRO_CHIEF'])
        ops['remember'](book, r, at)
    if market_history or explicit:
        assert book == {}
    else:
        h, = book.values()
        assert h.repeated and not h.flow_shortfall and h.reason == 'three missing signals'
        assert h.penalty(token,NOW) == int(age <= 110)
    return book


def inspect(ops, chosen, order):
    calls = []
    async def record(c):
        calls.append(c.mint)
        return c
    feed = Box(_rug_active=None, _inspect=record)
    job = ops['_inspect_batch'](feed, chosen, order, NOW+35, {})
    try:
        job.send(None)
    except StopIteration as result:
        assert [c.mint for c in result.value] == calls
    else:
        raise ValueError('unexpected suspension')
    assert calls == [chosen[i].mint for i in order] and len(calls) == len(set(calls))
    return tuple(calls)


def select(ops, settings, pool, mode, history, target, cursor, *, warned=False, reserved=False):
    funded = mode != 'reference'
    market = mode.startswith('market')
    flags = dict(armed=funded, authorized=funded, funded=funded, pending=False, positions=[],
                 reference_only=not funded, entry_strategy=ops['MARKET' if market else 'ORIGINAL'])
    state = Box(status={'scan_started_at':NOW}, reviews=history.copy(), watching=True, mode='live',
                warning_ready=True, issuer_warnings=frozenset({target.mint}) if warned else frozenset())
    feed = Box()
    exec(settings, ops, dict(self=state,view=flags,feeds=feed))
    assert (feed.funded_search,feed.migration_priority) == (funded,market)
    assert ops['market_session'](flags) == market
    prior = feed.prior_reviews
    seen = {target.mint:cursor-1}
    retries = ((target.mint,target.pair),) if reserved else ()
    kept, dropped = ops['_rotate'](pool,3,prior,retries,NOW,seen,funded_search=funded)
    chosen = ops['_shortlist'](kept,3,cursor,seen.copy(),rechecks=retries,funded_search=funded)
    if funded:
        new = ops['rotate_weak_lead'](chosen,pool,prior,seen,retries,cursor,NOW)
        if new is chosen:
            new = ops['rotate_warned_lead'](chosen,kept,feed.issuer_warnings,seen,prior,
                                             retries,cursor,NOW,migration_only=feed.migration_priority)
        chosen = new
    order = ops['_inspection_order'](chosen,NOW,reviewed=seen,rechecks=retries) if funded else range(len(chosen))
    return dropped,inspect(ops,chosen,order)


def paired(before,after,eligible):
    if before is None or after is None:
        return None
    a,b = set(before),set(after)
    assert len(a)==len(before) and len(b)==len(after)
    return dict(changed_penalty=len(eligible), before_only=len(a-b), after_only=len(b-a),
                affected_added=len((b-a)&eligible),
                order_only=int(a==b and before!=after))


def build():
    assert sys.version_info[:2] == (3,12) and __debug__
    ops,settings,digest = load()
    tokens = rows(ops)
    assert all(ops['_flow_tier'](c,NOW) == 3 and ops['entry_signal'](c)[0] == ops['ENTRY_READY']
               for c in tokens)
    modes = {}
    for mode in ('reference','funded_original','market_carry','market_only'):
        def pair(pool,target,cursor,age=45,**kw):
            histories = [memory(ops,target,mode,age,explicit=explicit) for explicit in (False,True)]
            outcomes = [select(ops,settings,pool,mode,h,target,cursor,**kw) for h in histories]
            a,b = outcomes
            assert len(a[1]) == len(b[1]) == 3
            def penalty(h,c):
                prior = h.get((c.mint,c.pair))
                return prior.penalty(c,NOW) if prior else 0
            changed_pools = {c.mint for c in pool if penalty(histories[0],c) != penalty(histories[1],c)}
            delta = paired(a[1],b[1],changed_pools)
            assert delta['before_only'] == delta['after_only'] == delta['affected_added']
            return dict(dropped=[a[0],b[0]], inspections=[[int(x[-1]) for x in z[1]] for z in outcomes],
                        **delta)
        eligible = int(mode != 'market_only')
        first = pair(tokens,tokens[0],10)
        low = pair(tokens,tokens[3],10)
        assert first['dropped'] == low['dropped'] == [eligible,0]
        assert first['after_only'] == eligible and low['after_only'] == 0
        assert pair(tokens,tokens[0],10,reserved=True)['after_only'] == 0
        assert pair(tokens,tokens[0],10,age=111)['after_only'] == 0
        assert pair(tokens,tokens[0],10,age=110)['after_only'] == eligible
        warned = pair(tokens,tokens[0],10,warned=True)
        assert warned['after_only'] == int(mode in ('reference','funded_original'))
        changed = [sum(pair(list(p),target,cycle)['after_only']
                       for p in permutations(tokens) for cycle in (10,11)) for target in tokens]
        modes[mode] = dict(lead=first,last=low,warning=warned,changed_by_rank=changed)
    assert paired([1,2,3],[1,3,2],set())['order_only'] == 1
    assert paired([1],None,set()) is None
    return dict(synthetic=True,trial02_fragments=digest,comparisons_per_rank=48,modes=modes,
                provider_sends_observed=None, approvals_observed=None)


def serialized():
    return json.dumps(build(),indent=2,allow_nan=False)+'\n'


if __name__ == '__main__':
    assert serialized() == (HERE/'Counts.json').read_text(encoding='utf-8')
    print('trial02 inspection comparisons passed')
