"""Reconcile exact paper quantities with trial02 price bounds, voters and policy.
No account, application, screen extract, provider or runtime interface.
"""
import ast
from decimal import Decimal as D
from pathlib import Path
import json
import runpy

HERE=Path(__file__).resolve().parent
IDEAS=HERE.parent
BASE=IDEAS.parents[1]
STAGE=BASE/'operator'/'trial02'
CALC=runpy.run_path(str(HERE/'review.py'))
COST=CALC['COST']
PRICES=runpy.run_path(str(IDEAS/'critic'/'band.py'))
from agents.trade import _round_trip_gap, estimated_round_trip_ok
from agents.proof import quoted_costs

# The same positive examples shared with Costs. No legs selected from independent rows.
ROWS={'500000':COST['examples']()['favorable_build'],
      **json.loads((BASE/'fixed/costs/Favorable.json').read_bytes())}
CHOICE={'500000':'calm_50','750000':'calm_75','820000':'retained_82'}


def original_checks():
    """Static source only. These execution requirements remain outside the quote test."""
    tree=ast.parse((STAGE/'live/admission.py').read_bytes())
    source,=[n for n in tree.body if getattr(n,'name','')=='entry_for']
    checks=[(n.lineno,ast.unparse(n.args[0])) for n in ast.walk(source)
            if isinstance(n,ast.Call) and ast.unparse(n.func)=='require']
    controls=("wallet.get('armed') is True","scan['approved'] is True",
              "decision.approved","verified.approved and","estimated_round_trip_ok(plan,")
    result={}
    for item in controls:
        n,=[line for line,condition in checks if item in condition]
        result[item]=n
    rerun,=[n.lineno for n in ast.walk(source) if isinstance(n,ast.Await)
            and 'VotingEngine().evaluate(' in ast.unparse(n)]
    result['independent_vote_recheck']=rerun
    assert result['decision.approved']<rerun<result['estimated_round_trip_ok(plan,']
    return result


def price_and_vote(row,option,expected):
    """Use both quoted outputs before projecting to the two minima carried by voters."""
    validate,rounded=PRICES['validate'],PRICES['rounded']
    assert row['bps']==75 and 0<row['buy_min']==row['sell_in']
    assert rounded(row['buy_out'])==row['buy_min']
    assert rounded(row['sell_out'])==row['sell_min']
    assert validate('BUY',row['size'],row['buy_min'],row['buy_out'])
    assert validate('SELL',row['sell_in'],row['sell_min'],row['sell_out'])
    tested=COST['paired'](row,20000,'1','1',1)
    assert tested['meets'] is expected
    ctx=CALC['fixture'](quoted=True,returned=row['sell_min'],tokens_quote_raw=row['buy_min'],
                        quote_usdc_price=1.,price=1.,mint_decimals=6,
                        **CALC['PROFILES'][option])
    assert ctx.token.entry_quote_raw==row['size'] and ctx.reference_only
    assert ctx.plan.gas_usd==.02
    rug,macro=CALC['assertions'](ctx,'YES','YES' if expected else 'NO')
    if not expected:
        assert '5% before rent' in macro['reason']
    debit,net,fees=quoted_costs(ctx.token,ctx.plan)
    assert debit==row['size'] and fees==40000 and net==row['sell_min']-fees
    assert net-debit*D('.95')==(0 if expected else -1)
    return ctx,dict(price_bounds=True,rug=rug['vote'],macro=macro['vote'],
                    minimum=row['sell_min'],net_micro_usd=int(net),
                    vs_cash_micro_usd=int(net-debit))


def reconcile():
    controls=original_checks()
    roster=json.loads((IDEAS/'residual/CeilingWitness.json').read_bytes())
    fields=('entry_raw','buy_out','tokens_raw','sell_out','returned_raw')
    keys=('size','buy_out','buy_min','sell_out','sell_min')
    prior=json.loads((HERE/'Result.json').read_bytes())
    out=[]
    for ballot in roster['synthetic']:
        k=str(ballot['entry_raw'])
        row=ROWS[k]
        assert [ballot[f] for f in fields]==[row[f] for f in keys]
        assert ballot['yes']==roster['ceiling']==9 and ballot['approved'] is False
        assert ballot['no']==sorted(CALC['BLOCKED'])
        ctx,edge=price_and_vote(row,CHOICE[k],True)
        assert (ctx.token.quote_at,ctx.token.exit_quote_at,ctx.now)==(
            ballot['quote_at'],ballot['exit_quote_at'],ballot['vote_at'])
        counter=dict(row,sell_out=row['sell_out']-1,sell_min=row['sell_min']-1)
        _,below=price_and_vote(counter,CHOICE[k],False)
        terms=dict(min_entry=ctx.limits.min_entry,max_entry=ctx.limits.max_entry)
        estimate=_round_trip_gap(ctx.plan,**terms)
        assert estimate>5 and not estimated_round_trip_ok(ctx.plan,**terms)
        old,=[r for r in prior['original_votes'] if r['plan']==CHOICE[k]]
        assert old['entry']==row['size'] and old['required_atoms']['1.0']==row['sell_min']
        assert all(t['macro']=='NO' for t in old['flat'])
        room,fit=COST['capacity'](row['size'],20000,'1',None)
        assert fit is (None if k=='500000' else False)
        out.append(dict(amount=row['size'],entry_minimum=row['buy_min'],
                        market_bands_and_quoted_vote=edge,one_atom_short=below,
                        reference_yes=ballot['yes'],approved=ballot['approved'],
                        distinct_plan_loss_pct=str(estimate),plan_pass=False,
                        research_room_before_setup_micro_usd=room,setup_fits=fit))
    assert {str(r['amount']) for r in out}==set(CHOICE)
    fail,=[r for r in prior['original_votes'] if r['plan']=='other_50']
    assert min(fail['required_atoms'].values())==535000>COST['upper'](500000)==526472
    return dict(artificial=True,one_usd_per_token=True,token_decimals=6,usdc_usd='1',
                atoms_per_usdc=1000000,shared_cost_source='fixed/costs',
                staged_admission_source_lines=controls,reference=out,
                more_expensive_50=dict(best_threshold=535000,upper=526472,
                                       compatible_build=False),
                eligible_observations=0,real_sales=0,rule_changes=0)
