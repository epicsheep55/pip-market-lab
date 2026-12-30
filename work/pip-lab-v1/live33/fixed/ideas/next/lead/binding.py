"""Checks the $8 sizing path against the quote record without casting a new vote."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
IDEAS=HERE.parents[1]
CTX=run_path(str(IDEAS/'residual/unsupported.py'))['inputs']
REFERENCE=run_path(str(IDEAS/'residual/fixture.py'))['reference']
CASE=run_path(str(HERE/'replay.py'))['synthetic']
from agents.proof import quote_problem,route_risk
from agents.trade import estimated_round_trip_ok,plan_and_limits


def compare():
    ctx,screen=CTX()
    case=CASE()
    terms=case['review']
    c=ctx.token
    # These two synthetic test clocks are distinct. Only quantities are shared.
    assert (c.entry_quote_raw,c.tokens_quote_raw,c.return_quote_raw)==(
        terms['pair']['size'],terms['pair']['buy_min'],terms['pair']['sell_min'])
    assert screen['reference_only'] and not quote_problem(c,ctx.plan,ctx.now)
    assert not route_risk(c,ctx.plan,ctx.now)
    assert not estimated_round_trip_ok(ctx.plan)
    assert D(terms['usdc'])/1_000_000+D(terms['native'])*D(terms['sol'])/1_000_000_000==8
    free=float(D(terms['usdc'])/1_000_000)
    # Feed only the planner with the constructed $8 profile. Never modify a decision.
    limits_case=REFERENCE('8.00')
    old,old_limits=plan_and_limits(c,limits_case)
    assert old.amount==.5 and not quote_problem(c,old,ctx.now)
    adjusted=dict(limits_case,equity=8.,cash=free)
    plan,limits=plan_and_limits(c,adjusted)
    assert limits==old_limits and plan.amount==.4 and free==7.4
    message=quote_problem(c,plan,ctx.now)
    assert message=='Quoted size changed'
    assert route_risk(c,plan,ctx.now)==message
    assert not estimated_round_trip_ok(plan,min_entry=limits.min_entry,max_entry=limits.max_entry)
    return dict(quote_raw=c.entry_quote_raw,reference_amount=str(old.amount),screening_equity='10',
                artificial_equity='8',available_usdc='7.4',planned_size=str(plan.amount),
                size_match=False,quote_problem=message,
                hypothetical_ballots_added=0,reference_approval=False,
                eligible_entries=0,eligible_sales=0,unspent_usdc=terms['usdc'],
                unspent_native=terms['native'],reference_estimate_pass=False,
                adjusted_estimate_pass=False,market_credit=0)
