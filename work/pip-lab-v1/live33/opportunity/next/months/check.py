"""PIP-466. Selected scanner methods, inert local response objects and a fixed clock.
Neither application tree is imported. No sockets, services, settings or route calls.
"""
import ast
import builtins
from collections import OrderedDict, defaultdict, deque
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from email.utils import formatdate, parsedate_to_datetime
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
from types import SimpleNamespace
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parents[5] / 'outputs/crypto_consensus'
STAGED = HERE.parents[2] / 'operator/staged'
START = 1_900_000_000
MINTS = tuple('a' * 31 + x for x in 'ABCDE')
PAIRS = tuple('b' * 31 + x for x in 'ABCDE')
ANCHOR = 'c' * 32
ENTRY = 'inert'
PARTS = {
    'core/models.py': 'MAX_AGE Candidate Batch',
    'agents/common.py': 'number fresh',
    'agents/proof.py': 'count',
    'agents/market.py': 'turnover_multiple',
    'data/review_memory.py': 'directional_counts measured_surge',
    'data/volume_windows.py': 'WINDOW MIN_WINDOWS HORIZON MAX_POOLS MAX_SAMPLES _valid unavailable VolumeWindows',
    'data/feeds.py': """
        WATCH_TTL WATCH_CAP WATCH_BATCH WATCH_INTERVAL MINT _address _num _count _map _rows _PricedPool
        _priced_pool _candidate _deepest_quotes _rank _watch_snapshot _active_total _active_pool
        _entry_hint _directional _flow_lead _warming_lead _flow_tier _flow_size _flow_summary
        _context_ids _update_quiet _rotate _shortlist _concentration _pool _contract_ok _audit
        _WatchedPool _DEFAULT_RESPONSE_BYTES _FULL_REPORT_BYTES _report_mint _only_keys _nonfinite
        _finite_float _decode_report""",
}
METHODS = """_fetch _discover _quotes _watch_due _watch_quotes _flow_mints _flow_matches _warm_flow
             _market _inspect scan""".split()


def require(ok, field):
    if not ok:
        raise ValueError('PIP-466 DEX snapshot mismatch: ' + field)


def extract(root):
    chosen, hashes = [], {}
    for file, names in PARTS.items():
        src = (root / file).read_text(encoding='utf-8-sig')
        index = {}
        for node in ast.parse(src).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                index[node.name] = node
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                index[node.targets[0].id] = node
        selected = [index[k] for k in names.split()]
        if file == 'data/feeds.py':
            methods = {n.name: n for n in index['MarketFeeds'].body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            selected += [methods[n] for n in METHODS]
        chosen.extend(selected)
        hashes[file] = hashlib.sha256(ast.dump(ast.Module(selected, [])).encode()).hexdigest()
    return compile(ast.Module(chosen, []), '<offline DEX fragments>', 'exec',
                   flags=__import__('__future__').annotations.compiler_flag, dont_inherit=True), hashes


class ConnectTimeout(Exception):
    """Stand-in HTTP transport exception."""


class Response:
    status_code = 200

    def __init__(self, content, at):
        self.body = json.dumps(content).encode()
        self.headers = {'date': formatdate(at, usegmt=True), 'age': '0'}

    async def aiter_bytes(self, _):
        yield self.body


class Listing:
    ids = ()

    async def discover(self, *args):
        return self

    async def reprice(self, *args, **kwargs):
        return {}, ''


class Reader:
    def __init__(self):
        self.at = START
        self.failed = True
        self.missing = set()
        self.changed = set()
        self.timestamp = START
        self.risk = []
        self.requested = []
        self.post_inspection_delay = 0

    def market(self, m):
        i = MINTS.index(m)
        return dict(chainId='solana', baseToken={'address': m, 'symbol': 'Test'},
                    pairAddress='z'*32 if m in self.changed else PAIRS[i],
                    quoteToken={'address': ANCHOR}, dexId='pumpswap',
                    priceUsd=10 + i + (self.timestamp-START)/1000,
                    liquidity={'usd': 80_000}, pairCreatedAt=(START-7200)*1000,
                    volume={'m5': 4000-i*300, 'h1': 30_000},
                    txns={'m5': {'buys': 15, 'sells': 10}}, priceChange={'m5': 4})

    def stream(self, method, url, **options):
        require(method == 'GET' and not options, 'non-discovery request')
        if url.startswith('risk/'):
            m = url.split('/')[1]
            require(m in MINTS and url == f'risk/{m}/report', 'unexpected report')
            self.risk.append(m)
            if self.failed:
                raise ConnectTimeout()
            return nullcontext(Response({'mint': m}, self.at))
        if url in ('dex/token-profiles/latest/v1', 'dex/token-boosts/latest/v1'):
            group = MINTS[:2] if 'profiles' in url else MINTS[1:3]
            return nullcontext(Response([{'chainId': 'solana', 'tokenAddress': m} for m in group], self.at))
        require(url.startswith('dex/tokens/v1/solana/'), 'unexpected transport path')
        ids = url.rsplit('/', 1)[1].split(',')
        self.requested += ids
        return nullcontext(Response([self.market(m) for m in ids if m not in self.missing], self.timestamp))


async def gather(*tasks):
    return [await task for task in tasks]


async def unchanged(client, candidate, *args):
    if len(client.risk) == 3:
        client.at += client.post_inspection_delay
    return candidate


async def context(client):
    return SimpleNamespace(leads=MINTS[3:], baseline=MINTS[3:], status='context', apply=lambda c: c)


async def gecko(kind):
    return (dict.fromkeys(MINTS[2:4]), 'trending') if kind == 'trending_pools' else ({}, 'new')


async def macros():
    return ((None, 'unused', []), (None, 'unused', []))


def isolated_import(name, *args):
    if name == 'data.tg_guest':
        return SimpleNamespace(direct_mode=lambda: False)
    raise RuntimeError('unexpected scanner import')


def create(code):
    reader = Reader()
    dummy = lambda *args, **kwargs: None
    env = dict(__name__='__main__', __builtins__={**vars(builtins), '__import__': isolated_import},
               dataclass=dataclass, field=field, replace=replace, NamedTuple=NamedTuple,
               re=re, math=math, json=json, OrderedDict=OrderedDict, deque=deque, defaultdict=defaultdict,
               Decimal=Decimal, localcontext=localcontext, median=median, inf=math.inf,
               nextafter=math.nextafter, parsedate_to_datetime=parsedate_to_datetime,
               asyncio=SimpleNamespace(timeout=lambda *_: nullcontext(), gather=gather),
               httpx=SimpleNamespace(URL=lambda u: SimpleNamespace(host=u.split('/')[0]), HTTPError=ConnectTimeout),
               time=SimpleNamespace(time=lambda: reader.at, monotonic=lambda: reader.at),
               RUG='risk', DEX='dex', USDC=ANCHOR, WSOL='d'*32, SPL='none', SPL_2022='none2',
               SKIP=frozenset(), market_context=context, token_links=lambda *_: {},
               mint_address=lambda v: bool(v), canonical_pump_address=lambda c: True,
               entry_signal=lambda c: (ENTRY,), ENTRY_READY=ENTRY,
               creator_rechecks=lambda *a, **kw: (), claim_rechecks=dummy, watch_pools=dummy,
               continue_history=dummy, shrine_status=lambda *_: '',
               prefetch_tape=lambda *_: nullcontext(), enrich=unchanged)
    exec(code, env)
    reader.volumes = env['VolumeWindows']()
    env['record_volume'] = lambda client, c, now: reader.volumes.observe(c, now)
    cls = type('FixtureFeeds', (), {name: env[name] for name in METHODS})
    state = cls()
    state.__dict__.update(client=reader, cooldown={}, history={}, cursor=0, reviewed={},
          _reviewed_identity={}, _resting_reviews={}, prior_reviews={}, _watched={}, _watch_poll=None,
          funded_search=False, direct_enabled=True, search_sol_price=None, scan_epoch=None,
          launches=SimpleNamespace(due=lambda *args: [], pending={}), _direct=Listing(), _popular=Listing(),
          _jupiter_ids=dummy, _quiet_leads={}, _direct_recent={}, _macros=macros, _gecko=gecko)
    return state


def cycle(state):
    reader = state.client
    reader.risk.clear()
    reader.requested.clear()
    task = state.scan([], 3)
    try:
        task.send(None)
    except StopIteration as stop:
        batch = stop.value
    else:
        task.close()
        raise ValueError('unexpected asynchronous activity')
    research = {c.mint: c for c in batch.research_quotes}
    selected = {c.mint: c for c in batch.candidates}
    require(reader.requested == list(MINTS), 'category overlap')
    require(len(reader.risk) == len(set(reader.risk)), 'inspection count')
    if reader.post_inspection_delay:
        require(len(reader.risk) == 3 and not selected, 'expired during inspection')
    else:
        require(set(reader.risk) == selected.keys(), 'inspection membership')
    require(selected.keys() == batch.marks.keys() == batch.quote_times.keys() ==
            batch.depths.keys() == batch.pairs.keys(), 'selected mark set')
    require(batch.marks_at == min(batch.quote_times.values(), default=None), 'oldest source time')
    for m, c in selected.items():
        require((batch.marks[m], batch.pairs[m], batch.quote_times[m], batch.depths[m]) ==
                (research[m].price, research[m].pair, research[m].observed_at, research[m].liquidity_usd),
                'mark and quote identity')
        require(c.closes == research[m].closes and c.observed_at == reader.timestamp, 'snapshot stamp')
        if reader.failed:
            require(c.audit_at is None and 'RugCheck: ConnectTimeout' in c.notes, 'risk timeout')
        else:
            require(c.audit_at == reader.at and c.contract_safe is False, 'report is not clearance')
    reports = 0 if reader.failed else len(selected)
    require(batch.sources['RugCheck'] == f'{reports}/{len(reader.risk)} reports', 'reports')
    return batch, research


def collect(code):
    # Reuse one failed scan as the starting state for isolated counterfactual recoveries.
    state = create(code)
    first, snapshots = cycle(state)
    require(len(snapshots) == 5 and len(first.marks) == 3 and len(state._watched) == 5, 'first scan')
    require(all(c.closes == (c.price,) for c in snapshots.values()), 'first observations')
    order = list(first.marks)
    same, changed, absent = order
    out = dict(timeout=[len(snapshots), len(state.client.risk), len(first.candidates),
                        sum(c.audit_at is not None for c in first.candidates),
                        len(first.marks), len(state.history), 0, None])
    from copy import deepcopy
    for case, delta, age in (('next', 60, 0), ('mixed', 60, 0), ('echo', 60, 60),
                             ('gap19', 19, 0), ('gap20', 20, 0), ('gap100', 100, 0),
                             ('gap101', 101, 0), ('age120', 120, 120), ('stale121', 121, 121),
                             ('expired_during_inspection', 119, 119)):
        # Fresh fixture bindings retain only data, never a live client or transport.
        next_state = create(code)
        for attr in ('history', 'cursor', 'reviewed', '_reviewed_identity', '_watched',
                     '_watch_poll', '_quiet_leads', '_resting_reviews', '_direct_recent'):
            setattr(next_state, attr, deepcopy(getattr(state, attr)))
        r = next_state.client
        r.volumes._pools = deepcopy(state.client.volumes._pools)
        r.failed, r.at, r.timestamp = False, START+delta, START+delta-age
        if case == 'expired_during_inspection':
            r.post_inspection_delay = 2
        if case == 'mixed':
            r.missing = {absent}
            r.changed = {changed}
        batch, current = cycle(next_state)
        length = 0 if case == 'stale121' else 4 if case == 'mixed' else 5
        expected_marks = 0 if r.post_inspection_delay else min(3, length)
        require(len(current) == length and len(batch.marks) == expected_marks, case + ' coverage')
        for m, c in current.items():
            if case == 'gap19':
                expected = (snapshots[m].price,)
                require(c.price != expected[0], 'fresh current mark distinct from last close')
            elif case in ('next', 'gap20', 'gap100', 'mixed') and m not in r.changed:
                expected = (snapshots[m].price, c.price)
            else:
                expected = (c.price,)
            require(c.closes == expected, case + ' same-pool history')
            require(c.volume_windows == 0, 'no extra five-minute reference')
            require(len(r.volumes._pools[(m, c.pair)]) == (1 if r.timestamp == START or m in r.changed else 2),
                    case + ' volume observations')
        if case == 'mixed':
            require(absent not in current and absent not in batch.marks, 'carried missing mark')
            require(any(k[0] == absent and len(v) == 1 for k, v in next_state.history.items()), 'retained history')
            require(not any(k[0] == changed and k[1] == snapshots[changed].pair for k in next_state.history),
                    'old pair retained')
        if case == 'stale121':
            require(not next_state.history and not batch.marks and not current, 'stale scan cleared')
        if case in ('echo', 'age120'):
            require(set(batch.quote_times.values()) == {START}, 'echo relabeled')
        count = len(batch.marks)
        out[case] = [len(current), len(r.risk), len(batch.candidates),
                     sum(c.audit_at is not None for c in batch.candidates), count, len(next_state.history),
                     sum(len(c.closes) == 2 for c in current.values()), len(first.marks.keys() & batch.marks.keys())]
    return out


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    a, ha = extract(BASELINE)
    b, hb = extract(STAGED)
    left, right = collect(a), collect(b)
    require(left == right, 'staged behavior')
    return dict(synthetic=True, ordinary_watch=True, funded_search=False, held_positions=0,
                columns=['research_quotes','inspected','retained_candidates','retained_reports','dex_marks','price_histories',
                         'two_close_histories','same_selected_mints_as_first'],
                matched_results=left, matching_ast=ha == hb, baseline=ha, staged=hb,
                route_observation=None, fresh_sales=0)


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE/'Counts.json').read_text(encoding='utf-8'), 'Counts.json')
    print('PIP-466 DEX timeouts, recovery and identity controls verified.')

