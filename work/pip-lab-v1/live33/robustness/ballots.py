"""PIP-463. Run isolated scanner expressions, proof checks and votes on invented records."""
from __future__ import annotations
import ast
from collections import namedtuple
from decimal import Decimal,localcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as N

ROOT=Path(__file__).resolve().parents[4]/'outputs/crypto_consensus'
NOW=2_000_000_000
Decision=namedtuple('Decision','votes yes vetoes approved faults')


def source(file):
    return ast.parse((ROOT/file).read_text(encoding='utf-8-sig'))


def select(tree,names):
    found={}
    for node in tree.body:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in names:
            found[node.name]=node
        elif isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            if node.targets[0].id in names:
                found[node.targets[0].id]=node
    if set(found)!=set(names):
        raise ValueError(('Missing source fragment',set(names)-set(found)))
    return list(found.values())


def expression(tree,target):
    node,=[x.value for x in ast.walk(tree) if isinstance(x,ast.Assign)
           and any(ast.unparse(t)==target for t in x.targets)]
    return node


def compile_parts():
    # Modules contain other services. Import none of them. Compile only the indicated pure snippets.
    pieces={
       'core/models.py':'ROLE_NAMES AGENTS VETOES APPROVALS MAX_AGE MAX_SLIPPAGE_PCT',
       'agents/common.py':'number fresh vote missing',
       'agents/proof.py':'count recent_sale migration_problem quote_problem impact_text quoted_costs route_risk QUOTE_TTL MIGRATION_TTL',
       'agents/risk.py':'MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues rug_guard macro_chief',
       'core/voting_engine.py':'valid tally'}
    env=dict(Decimal=Decimal,localcontext=localcontext,Decision=Decision)
    hashes={}
    for file,names in pieces.items():
        body=select(source(file),names.split())
        part=ast.Module(body=body,type_ignores=[])
        hashes[file]=sha256(ast.dump(part).encode()).hexdigest()
        exec(compile(part,file,'exec'),env)
    rule=expression(source('core/pipeline.py'),"self.status['risk_outage']")
    hashes['core/pipeline.py:risk_outage']=sha256(ast.dump(rule).encode()).hexdigest()
    expr=compile(ast.Expression(body=rule),'risk_outage','eval')
    env['outage']=lambda tokens,preview=False:eval(expr,{'tokens':tokens,'preview':preview})
    assert len(env['AGENTS'])==12 and env['VETOES']=={'RUG_GUARD','MACRO_CHIEF'} and env['APPROVALS']==10
    return env,hashes


def synthetic(**changed):
    # All non-risk ballots are deliberately optimistic to test whether the two vetoes are binding.
    data=dict(audit_at=NOW,observed_at=NOW,contract_safe=True,mint_disabled=True,freeze_disabled=True,
        largest_pct=2.,top10_pct=15.,lp_locked_pct=100.,liquidity_usd=30000,age_minutes=20,
        dev_rugs=0,dev_dumps=0,mint='invented-token',pair='invented-pool',creator='invented-creator',
        seller_wallets=2,flow_at=NOW,sale_at=NOW,macro_at=NOW,btc_change_pct=1.,sol_change_pct=2.,
        volatility_pct=4.,migration_verified=None,quote_full=True,quote_status='verified',
        quote_pool='invented-pool',quote_mint_in_scope='invented-token',quote_at=NOW-3,
        exit_quote_at=NOW-2,entry_quote_raw=500000,tokens_quote_raw=9000,return_quote_raw=499000,
        impact_pct=.1,quote_usdc_price=1.)
    return N(**dict(data,**changed))


def sync_vote(coroutine):
    # Both isolated ballots are synchronous computations wrapped in async def.
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coroutine.close()
    raise AssertionError('Risk evaluation unexpectedly performed I/O')


def ballot(c,e):
    ctx=N(token=c,now=NOW,halted=False,equity=8.,cash=8.,positions=0,stale=False,
          plan=N(amount=.5,gas_usd=.001),limits=N(min_entry=.42,max_entry=.62,floor=1))
    rug=sync_vote(e['rug_guard'](ctx))
    macro=sync_vote(e['macro_chief'](ctx))
    votes=[e['vote'](v,True,80,'synthetic control') for v in e['AGENTS'] if v not in e['VETOES']]
    result=e['tally']([*votes,rug,macro])
    assert len(result.votes)==12 and not result.faults
    return dict(yes=result.yes,vetoes=list(result.vetoes),tally_pass=result.approved,
                rug=[rug['vote'],rug['confidence']],macro=[macro['vote'],macro['confidence']])


def run():
    e,hashes=compile_parts()
    outage=e['outage']
    passed=synthetic()
    no_audit=synthetic(audit_at=None,contract_safe=None)
    no_macro=synthetic(macro_at=None,sol_change_pct=None,btc_change_pct=None,volatility_pct=None)
    case={
        'complete':([passed],False,[12]),
        'three_reports_missing':([no_audit]*3,True,[11]*3),
        'three_missing_and_no_route':([synthetic(audit_at=None,contract_safe=None,quote_full=False)]*3,True,[10]*3),
        'macro_missing':([no_macro],True,[11]),
        'split_evidence':([no_audit,no_macro],True,[11,11]),
        'one_paired_candidate':([no_audit,no_macro,passed],False,[11,11,12]),
        'both_at_600':([synthetic(audit_at=NOW-600,macro_at=NOW-600)],False,[12]),
        'audit_at_601':([synthetic(audit_at=NOW-601)],False,[11]),
        'future_macro':([synthetic(macro_at=NOW+1)],False,[11]),
        'old_macro':([synthetic(macro_at=NOW-601)],False,[11]),
        'unverified_contract':([synthetic(contract_safe=None)],False,[11]),
        'adverse_macro':([synthetic(btc_change_pct=-6.)],False,[11]),
        'missing_route':([synthetic(quote_full=False)],False,[11]),
        'empty':([],False,[])}
    result={}
    for name,(tokens,flag,yes) in case.items():
        f=outage(tokens)
        outcomes=[ballot(c,e) for c in tokens]
        assert f is flag and [x['yes'] for x in outcomes]==yes,name
        for n,x in zip(yes,outcomes,strict=True):
            assert x['tally_pass']==(n==12) and len(x['vetoes'])==12-n,name
        result[name]=dict(risk_outage=f,ballots=[12]*len(tokens),votes=outcomes)
    assert not outage([no_audit],preview=True)
    assert result['three_reports_missing']['votes'][0]['vetoes']==['RUG_GUARD']
    assert result['macro_missing']['votes'][0]['vetoes']==['MACRO_CHIEF']
    return dict(fragment_hashes=hashes,scenarios=result,preview_outage=False,
                assumed_other_yes=10,observed_ballots=False,market_credit=0)
