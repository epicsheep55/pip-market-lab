"""Offline reference-vote diagnostic, never a route, transaction, or policy change."""
from dataclasses import replace
from fractions import Fraction
from math import ceil
from pathlib import Path
import asyncio
import runpy
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
STAGE=BASE/'operator'/'trial02'
v=runpy.run_path(str(HERE/'risk_cases.py'))
fixture,evaluate=v['fixture'],v['evaluate']
reference=runpy.run_path(str(HERE.parent/'residual'/'fixture.py'))['reference']
sys.path.insert(0,str(STAGE))
try:
    from core.voting_engine import VotingEngine
    from core.models import APPROVALS, AGENTS, VETOES
    from agents.proof import quoted_costs
finally:
    sys.path.pop(0)

PROFILES={
    'calm_50': dict(liquidity=30000),
    'other_50':dict(liquidity=30000,calm=False),
    'calm_75': dict(liquidity=75000),
    'retained_82':dict(liquidity=100000,capital='8.20'),
    'calm_100':dict(liquidity=100000),
}
COST=runpy.run_path(str(BASE/'fixed'/'costs'/'model.py'))
SHARED=COST['examples']()
BLOCKED={'POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER'}


def fixed_threshold(ctx,rate):
    r=Fraction(str(rate))
    return ceil((ctx.token.entry_quote_raw*max(r,1)*Fraction(19,20)
                 +2*Fraction(str(ctx.plan.gas_usd))*1_000_000)/min(r,1))


def assertions(ctx,rug,macro):
    rg,mc,ps=evaluate(ctx)
    assert (rg['vote'],mc['vote'],ps['vote'])==(rug,macro,'NO'),(rg,mc,ps)
    return rg,mc


def numeric():
    rows=[]
    for label,opts in PROFILES.items():
        base=fixture(quoted=True,**opts)
        size=base.token.entry_quote_raw
        flat=[]
        limits={}
        for rate in (.995,1.,1.005):
            cutoff=fixed_threshold(base,rate)
            if size in COST['SIZES']:
                gas=int(base.plan.gas_usd*1_000_000)
                assert COST['quote'](size,cutoff,gas,str(rate))['need95']==cutoff
            for atom in (cutoff-1,cutoff):
                ctx=fixture(quoted=True,returned=atom,quote_usdc_price=rate,**opts)
                _,vote=assertions(ctx,'YES','NO' if atom<cutoff else 'YES')
                if atom<cutoff:
                    assert '5% before rent' in vote['reason']
            limits[str(rate)]=cutoff
        for bps in (74,75):
            # Flat quotes before slippage, $1 per token, six decimals throughout.
            minimum=COST['minimum'](size,bps)
            back=COST['minimum'](minimum,bps)
            if size==500000:
                original=SHARED['flat_order' if bps==74 else 'flat_build']
                assert (minimum,back)==(original['buy_min'],original['sell_min'])
            ctx=fixture(quoted=True,tokens_quote_raw=minimum,returned=back,
                        quote_usdc_price=1. if bps==75 else None,**opts)
            _,vote=assertions(ctx,'YES','NO')
            assert '5% before rent' in vote['reason']
            debit,net,fees=quoted_costs(ctx.token,ctx.plan)
            assert debit==size and net==back-fees
            flat.append(dict(bps=bps,entry_min=minimum,reverse_min=back,
                             after_fee_usd_micro=int(net),macro=vote['vote']))
        upper=COST['upper'](size) if size in COST['SIZES'] else None
        rows.append(dict(plan=label,entry=size,leg_usd=base.plan.gas_usd,
                         required_atoms=limits,flat=flat,build_upper=upper))
    return rows


def favorable(**change):
    pair=SHARED['favorable_build']
    kwargs=dict(quoted=True,liquidity=30000,returned=pair['sell_min'],
                tokens_quote_raw=pair['buy_min'],closes=(.98,.99,1.),change_5m=2.)
    return fixture(**(kwargs|change))


def roster():
    # Positive price trigger, populated artificial inputs for every non-execution voter.
    c=favorable(whale_net_usd=950.,whale_dominance_pct=40.,flow_wallets=18,
                seller_wallets=6,dev_prior_launches=2,dev_at=994,
                volume_windows=3,volume_median_5m=1500.,volume_5m=3000.,
                buys_5m=18,sells_5m=12,buy_share_pct=62.,wash_pct=8.,
                x_at=994,x_mentions=25,x_independent=20,x_bot_pct=5.,x_velocity_pct=40.,
                tg_at=994,tg_mentions=20,tg_independent=14,tg_bot_pct=4.,tg_velocity_pct=38.,
                tg_forwarded=1,tg_x_copies=0)
    five=evaluate(c,True)
    assert (five[0]['vote'],five[1]['vote'])==('YES','YES')
    assert five[3]['reason'].startswith('Trigger met')
    d,plan=asyncio.run(VotingEngine().evaluate(c.token,reference(),now=c.now))
    by_name={b['agent']:b for b in d.votes}
    assert all(by_name[b['agent']]==b for b in five)
    assert plan==c.plan and not d.approved and not d.vetoes and not d.faults
    assert set(VETOES)=={'RUG_GUARD','MACRO_CHIEF'} and APPROVALS==10
    assert {b['agent'] for b in d.votes if b['vote']=='NO'}==BLOCKED
    assert d.yes==len(AGENTS)-len(BLOCKED)==9
    return dict(yes=d.yes,needed=APPROVALS,approved=d.approved,
                reference_only=c.reference_only,faults=list(d.faults),vetoes=list(d.vetoes),
                result={k:b['vote'] for k,b in by_name.items()},
                blocked={b['agent']:b['reason'] for b in five[2:]})


def challenges():
    initial=dict(observed_at=930,audit_at=930,migration_at=930,macro_at=930,sale_at=925,flow_at=930)
    cases=[
        ('clean',{},'YES','YES'),
        ('missing_quote',{'quote_full':False},'YES','NO'),
        ('wrong_pool',{'quote_pool':'other'},'YES','NO'),
        ('cost_one_atom_short',{'returned':514999},'YES','NO'),
        ('charge_mode_changed',{'calm':False},'YES','NO'),
        ('rate_changed_low',{'quote_usdc_price':.995},'YES','NO'),
        ('rate_changed_high',{'quote_usdc_price':1.005},'YES','NO'),
        ('no_lock',{'lp_locked_pct':98.99},'NO','YES'),
        ('lock_edge',{'lp_locked_pct':99.},'YES','YES'),
        ('depth_edge',{'liquidity':25000},'YES','YES'),
        ('depth_short',{'liquidity':24999.99},'NO','YES'),
        ('largest_holder',{'largest_pct':10.01},'NO','YES'),
        ('min_age',{'age_minutes':10},'YES','YES'),
        ('too_young',{'age_minutes':9.99},'NO','YES'),
        ('stale_market',{'observed_at':879},'NO','YES'),
        ('stale_audit',{'audit_at':399},'NO','YES'),
        ('stale_macro',{'macro_at':399},'YES','NO'),
        ('leg_edge',dict(initial,quote_at=940,exit_quote_at=952),'YES','YES'),
        ('too_slow',dict(initial,quote_at=940,exit_quote_at=953),'YES','NO'),
        ('expired',dict(initial,quote_at=939,exit_quote_at=950),'YES','NO'),
        ('impact_edge',{'impact_pct':1.},'YES','YES'),
        ('excess_impact',{'impact_pct':1.0001},'YES','NO'),
        ('missing_migration',{'migration_verified':None},'YES','YES'),
    ]
    result={}
    for case,kwargs,r,m in cases:
        rg,mc=assertions(favorable(**kwargs),r,m)
        result[case]=[rg['vote'],mc['vote']]
    for k in ('halted','stale','positions'):
        _,mc=assertions(replace(favorable(),**{k:3 if k=='positions' else True}),'YES','NO')
        result[k]=['YES',mc['vote']]
    return result


def report():
    result=dict(artificial=True,route_observed=False,review_only=True,
                original_votes=numeric(),full_roster=roster(),conditions=challenges(),
                illustrative_build=SHARED['favorable_build'])
    assert not any(k.startswith(('live.','data.')) for k in sys.modules)
    return result
