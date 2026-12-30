"""Trial 02 evidence and proof functions applied only to artificial measurements."""
import ast
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from hashlib import sha256
import math
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
LIVE = HERE.parents[1]
TRIAL = LIVE/'operator/trial02'
M = runpy.run_path(str(LIVE/'validation/matrix.py'))
A = runpy.run_path(str(LIVE/'validation/critic/next/adapter.py'))
require = A['require']
EXEC = runpy.run_path(str(HERE.parent/'execution/fixture.py'))
PINS = {
    **EXEC['PIN'],
    'core/models':'b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a',
    'core/evidence_status':'db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9',
    'core/pipeline':'bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1',
    'core/quote_monitor':'d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b',
    'core/health':'d63f2c29c108fd6d3cfb2343d9e1223128ece78a7f0092afc4f9beb99b9b6c10',
}


def pinned(name):
    raw = (TRIAL/(name+'.py')).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], 'source changed ' + name)
    return raw


def load():
    e = dict(__name__='__main__', dataclass=dataclass, replace=replace, Decimal=Decimal,
             localcontext=localcontext, math=math, _default=lambda _: 'off')
    def select(name, choices):
        choices = set(choices.split())
        selected = [n for n in ast.parse(pinned(name)).body if (
            isinstance(n, (ast.ClassDef,ast.FunctionDef)) and n.name in choices
            or isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', None) in choices)]
        require(len(selected) == len(choices), 'source functions ' + name)
        exec(compile(ast.Module(body=selected,type_ignores=[]), '<isolated definitions>', 'exec'),e)
    select('core/models', 'Candidate Plan MAX_AGE GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT')
    select('agents/common', 'number fresh')
    select('agents/proof', 'QUOTE_TTL MIGRATION_TTL count quote_problem impact_text quoted_costs '
                           'route_risk dev_complete social_complete migration_problem volume_complete')
    select('core/evidence_status', 'describe')
    select('data/route_preview', 'priced')
    e['route_preview'] = SimpleNamespace(priced=e['priced'])
    select('data/entry_quotes', 'clear_quote check_preview_rate')
    select('core/quote_monitor', '_time summarize_quotes')
    _, e['scanner'] = A['build'](pinned('core/quote_monitor'),pinned('core/health'),M)
    branch, = [n for n in ast.walk(ast.parse(pinned('core/pipeline'))) if isinstance(n,ast.If)
               and ast.unparse(n.test) == 'decision.approved and current != book and (not preview)']
    require(isinstance(branch.body[2],ast.If), 'branch shape')
    selector = ast.If(test=branch.test, body=[branch.body[2]], orelse=[])
    e['selector'] = compile(ast.fix_missing_locations(ast.Module(body=[selector],type_ignores=[])),
                            '<post-vote recheck only>', 'exec')
    return e


def refresh(e, token, plan, *, old=1., current=1., approved=False, preview=False, amount=.5):
    """Run just the pinned size/rate branch under an artificial decision."""
    scope = dict(e, token=token, plan=plan, decision=SimpleNamespace(approved=approved),
                 book={'usdc_price':old,'size':plan.amount}, current={'usdc_price':current,'size':amount},
                 preview=preview, client=object(), make_plan=lambda t,b: replace(plan,amount=b['size']))
    exec(e['selector'],scope)
    return scope['token']


def candidate(e, f, method):
    """Rehydrate measured fields. Order is an equivalent downstream control."""
    require(method in ('Order','Build') and f['synthetic'] is True and f['authority'] is False,
            'synthetic only')
    c = e['Candidate'](f['asset'],'LAB',f['price'],999.,pair=f['pool'],mint_decimals=f['decimals'],
                       token_program='legacy',mint_check='verified',dex_id='pumpswap',quote_mint='USD')
    if not f['full']:
        return e['clear_quote'](c,f['reason'])
    buy, sell = f['entry'], f['exit']
    require(f['observed_inputs'] == [buy['input'],sell['input']] and buy['minimum'] == sell['input'],
            'different exit amount')
    require(f['sent'] == [buy['at'],sell['at']] and buy['at'] <= sell['at'] <= f['finished']
            <= buy['at']+12 and f['reason']=='verified', 'leg order')
    return replace(c, quote_at=buy['at'],exit_quote_at=sell['at'],entry_quote_raw=buy['input'],
                   tokens_quote_raw=buy['minimum'],return_quote_raw=sell['minimum'],
                   impact_pct=max(float(x['impact_pct']) for x in (buy,sell)),quote_full=True,
                   quote_status='verified',quote_pool=c.pair,quote_mint_in_scope=c.mint,
                   quote_usdc_price=f['usdc'] if method=='Build' else None)


def diagnostic(e, method, token, plan, now, verified_scan_rate):
    """The input rate must come from the same scan. This function never alters a vote."""
    if method not in ('Order','Build'):
        return 'origin_unknown'
    if e['quote_problem'](token,plan,now):
        return 'proof_rejected'
    if method == 'Order':
        return 'generic_unbound' if token.quote_usdc_price is None else 'origin_mismatch'
    if token.quote_usdc_price is None:
        return 'bound_rate_missing'
    if not e['priced'](token,verified_scan_rate):
        return 'current_rate_unverified'
    if not e['check_preview_rate'](token,verified_scan_rate).quote_full:
        return 'rate_changed'
    return 'same_bound_rate'


def publication(e, c, plan, review=1003., observed=1004.):
    """Rebuild public evidence and monitor, then pass through the actual read-only health code."""
    describe = e['describe'](c,plan,review)
    covered = describe['quote_coverage']
    row = M['scan'](covered, describe['quote_status'], at=review, amount=plan.amount)
    require(row['quote_status'] == describe['quote_status'], 'row description')
    if covered:
        row.update(quote_at=c.quote_at,exit_quote_at=c.exit_quote_at)
    s = M['status']([row], at=review+.25)
    for w in s['workers'].values():
        w.update(started_at=700,heartbeat=observed,last_at=review)
    m = s['quote_monitor'] = e['summarize_quotes'](s)
    require(bool(m), 'invalid publication')
    snapshots = {'status.json':s,
                 'guardian.json':dict(pid=1,supervisor_pid=2,guardian_id='test',state='running',at=observed),
                 'supervisor.json':dict(pid=2,worker_pid=3,guardian_pid=1,guardian_id='test',
                                        run_id='synthetic',state='running',at=observed)}
    env = e['scanner']
    env['read'] = lambda p:snapshots[p.name]
    health = env['health'](M['Virtual'](),now=observed)
    return dict(proof=e['quote_problem'](c,plan,review), risk=e['route_risk'](c,plan,review),
                status=describe['quote_status'], coverage=covered, complete=m['complete'],
                failed=m['failed'], deadline=m['fresh_until'], state=health['jupiter_quote_state'],
                recent=health['jupiter_recent_quotes'], approvals=health['approval_count'])
