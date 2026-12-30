"""PIP-466. Current USD marks, public history and scheduling under inert responses."""
import ast
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ROOTS = (LAB.parents[1] / 'outputs/crypto_consensus', LAB / 'live33/operator/staged')
NOW = 10_000


def parse(root):
    files = {
        'agents/common.py': 'number fresh',
        'core/models.py': 'MAX_AGE',
        'agents/risk.py': 'MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues',
        'agents/strength.py': 'identity Point point History usable marks _price_window',
        'data/market_checks.py': 'Unavailable usd_quotes screen',
    }
    nodes = []
    for filename, names in files.items():
        index = {}
        for n in ast.parse((root/filename).read_text(encoding='utf-8-sig')).body:
            if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                index[n.name] = n
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
                index[n.targets[0].id] = n
        nodes.extend(index[k] for k in names.split())
    part = ast.Module(nodes, [])
    assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(part))
    async def gather(*jobs):
        return [await job for job in jobs]
    ops = dict(__name__='__main__', dataclass=dataclass, math=math, Candidate=Box,
               asyncio=Box(gather=gather), time=Box(time=lambda: NOW),
               USDC='anchor1', WSOL='anchor2', PRICE='inert', mint_address=bool,
               replace=lambda row, **k: Box(**(vars(row) | k)))
    exec(compile(part, '<isolated price and holder checks>', 'exec', dont_inherit=True), ops)
    return ops, sha256(ast.dump(part).encode()).hexdigest()


def sample(i, at=NOW, audit=True):
    return Box(mint=f'm{i}', pair=f'p{i}', quote_mint='anchor1', dex_id='pumpswap',
               token_program='program', price=3., observed_at=at, source='live',
               liquidity_usd=30_000, age_minutes=60, dev_rugs=None, dev_dumps=None,
               audit_at=at if audit else None, top10_pct=18 if audit else None,
               largest_pct=4 if audit else None, lp_locked_pct=99 if audit else None,
               mint_disabled=True if audit else None, freeze_disabled=True if audit else None,
               contract_safe=True if audit else None, quote_check='previous')


def refresh(ops):
    request_lists = []
    async def request(_, method, key, *, ttl, params):
        assert (method, key, ttl) == ('GET', 'inert', 60)
        ids = params['ids'].split(',')
        request_lists.append(ids)
        return {m: dict(usdPrice=2., blockId=5000+off) for m, off in zip(ids, offsets, strict=True)
                if off is not None}
    async def verify(_, rows):
        return rows, 'synthetic', slot
    ops.update(_request=request, verify_mints=verify)
    def scan(batch, wallet=False):
        job = ops['screen'](None, batch, 1, wallet, plan_quotes=True)
        try:
            job.send(None)
        except StopIteration as stop:
            checked, status = stop.value
        else:
            raise AssertionError('unexpected asynchronous boundary')
        return (status['Jupiter'], sum(c.quote_check.startswith('Jupiter USD ') for c in checked),
                sum(not ops['rug_issues'](c, NOW) for c in checked), checked)
    slot, offsets = 5000, [0, 0, -180, 96, 0]
    before = scan([sample(i, audit=False) for i in range(3)])
    after = scan([sample(i) for i in range(3)])
    assert before[:3] == ('5/5 USD marks', 3, 0)
    assert after[:3] == ('5/5 USD marks', 3, 3)
    offsets = [-180, 96, -181, 97, None]
    missing = scan(after[3])
    assert missing[:3] == ('2/5 USD marks', 0, 3)
    assert all(c.quote_check == 'no Jupiter USD mark' for c in missing[3])
    slot = None
    no_slot = scan(after[3])
    assert no_slot[:3] == ('waiting for finalized slot', 0, 3)
    assert all(c.quote_check == 'no Jupiter USD mark' for c in no_slot[3])
    skipped = scan(after[3], wallet=True)
    assert skipped[1] == 0 and len(request_lists) == 4
    assert all(c.quote_check == 'wallet preflight only' for c in skipped[3])
    slot, offsets = 5000, [0, 0, 0, 0]
    changed = scan([sample(0), sample(0), sample(3)])
    assert changed[0] == '4/4 USD marks'
    assert request_lists == [['anchor2','anchor1','m0','m1','m2']]*4 + [['anchor2','anchor1','m0','m3']]
    return dict(columns=['label','candidate_usd_marks','candidates_without_rug_issues'],
                timeout=list(before[:3]), recovery=list(after[:3]), unusable=list(missing[:3]),
                slot_missing=list(no_slot[:3]), refreshed_unique_ids=len(request_lists[-1]),
                wallet_active_usd_reads=0)


def history(ops):
    point, make, marks = (ops[k] for k in ('point','History','marks'))
    prior = tuple(point(sample(0, t, audit=t != 9700), i, t)
                  for i,t in enumerate((9100,9400,9700), 1))
    def context(*, obs=0, audit=0, at=0, same=True, rows=prior):
        c = sample(0)
        c.observed_at -= obs
        c.audit_at -= audit
        if not same:
            c.pair = 'other'
        return Box(token=c, reference_only=False, now=NOW,
                   market=make(point(c,4,NOW-at), rows,False,True))
    usable = lambda **changes: ops['usable'](context(**changes))
    assert usable() and usable(obs=90,audit=120) and not usable(obs=91)
    assert not usable(audit=121) and not usable(same=False)
    assert usable(at=30,obs=30,audit=30) and not usable(at=31,obs=31,audit=31)
    h, short = context().market, context(rows=prior[1:]).market
    assert list(marks(h)) == [9100,9400,9700,NOW]
    assert list(marks(h, holders=True)) == [9100,9400,NOW]
    assert len(marks(short)) == 3 and not marks(short, holders=True)
    assert ops['_price_window'](marks(h), NOW) == (9400,9700,NOW)
    return dict(verified_market_window_only=True, prior_points=3, outage_points=1,
                price_depth_marks=4, holder_marks=3, without_earliest=[3,0],
                age_limits_inclusive_seconds=dict(decision=30, dex=90, audit=120))


def check(root):
    ops, digest = parse(root)
    return dict(fragment_sha256=digest, usd=refresh(ops), history=history(ops))


def run(relative):
    return runpy.run_path(str(HERE / relative))


def build():
    original, staged = map(check, ROOTS)
    assert original == staged
    proposal = run('proposal.py')['check']()
    before = run('critic/check.py')['check']()
    after = run('critic/regression/check.py')['check']()
    replay = run('months/regression/check.py')['build']('candidate')
    assert not replay['findings']['changed_controls']
    assert replay['source_sha256'][1] == proposal['proposed_sha256']
    return dict(synthetic=True, operator_context_only=dict(cycle=17664, chosen=3, reports=0,
                connect_timeouts=3, route_attempts=0, usd_marks=[5,5]),
                matched_mark_checks=staged, snapshots=proposal,
                synthetic_original=before, synthetic_proposal=after,
                archive_controls_unchanged=len(replay['findings']['controls']),
                independent_live_observations=0, verified_new_quotes=0, fresh_sales=0)


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    assert serialized() == (HERE / 'Result.json').read_text(encoding='utf-8')
    print('PIP-466 recovery replay passed.')
