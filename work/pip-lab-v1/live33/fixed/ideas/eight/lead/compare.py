"""Apply the original numerical planner to the fixed synthetic cases in Plan.md."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
PREVIEW=HERE.parents[2]/'costs/next/row.py'
if sha256(PREVIEW.read_bytes()).hexdigest()!='d0b376c4df3c8c66daace372b51030ecaea61420f1ea68f979d0107143b481d4':
    raise ValueError('Cost assumptions changed')
COST=run_path(str(PREVIEW))
TEST=COST['fixture']()
PAPER=run_path(str(HERE/'paper_plan.py'))
CASES=[('base',30000,5),('middle',50000,5),('upper',100000,5),('higher_fee',100000,13)]


def entry(amount,charge,deposit):
    """Par-only pressure on entry limits. Cost model constants only, no simulated sale."""
    assert TEST['rate']==TEST['review_rate']=='1' and TEST['sol']=='60'
    p=D(amount)/1_000_000
    total=p+charge+deposit
    cap=D(COST['C'])/1_000_000
    return dict(debit_usd=str(total),room_usd=str(cap-total),research_cap_ok=total<=cap,
                balance_cap_ok=total<=D('.80'))


def constraints(row):
    assert row['profile']=='balance_no_pause' and row['frame']=='eight'
    assert row['maximum_raw']==row['equity_micro']//10==800000
    fee=D(row['gas_micro'])/1_000_000
    amount=row['amount_raw']
    unit=D(TEST['sol'])/1_000_000_000
    ceiling=COST['FEE']*unit
    locked=TEST['target']*unit
    assert ceiling==D('0.003') and locked==D('0.0452685') and TEST['bridge']==0
    cash=D(TEST['usdc'])/1_000_000
    assert cash==D('7.4') and cash+TEST['native']*unit==D(8)
    return dict(input_raw=amount,reference_gas_micro=row['gas_micro'],
                fixed_allowance_no_setup=entry(amount,fee,0),
                sol_ceiling_no_setup=entry(amount,ceiling,0),
                sol_ceiling_one_deposit=entry(amount,ceiling,locked))


def generate():
    by_case={}
    for tag,depth,vol in CASES:
        feature=dict(liquidity_usd=depth,whale_wallets=3,btc_change_pct=0,
                     sol_change_pct=0,volatility_pct=vol)
        rows={}
        for profile in (PAPER['FIXED'],PAPER['BALANCE']):
            for frame in ('eight','reference'):
                row=PAPER['paper_plan'](profile=profile,frame=frame,**feature)
                assert row['minimum_raw']<=row['amount_raw']<=row['maximum_raw']
                assert row['amount_raw']<=min(row['cash_micro'],row['equity_micro']//10)
                assert row['estimated_round_trip_ok']==(
                    tag=='upper' and profile=='fixed' and frame=='reference')
                rows[profile+'/'+frame]=row
        caps=constraints(rows['balance_no_pause/eight'])
        by_case[tag]=dict(features=feature,plans=rows,entry_comparisons=caps)
    assert [x['entry_comparisons']['input_raw'] for x in by_case.values()]==[400000,600000,800000,400000]
    assert [x['entry_comparisons']['sol_ceiling_one_deposit']['research_cap_ok']
            for x in by_case.values()]==[True,False,False,True]
    return dict(synthetic=True,usdc_usd=TEST['rate'],sol_usd=TEST['sol'],
                target_lamports=TEST['target'],entry_cap_micro=COST['C'],cases=by_case,
                price_requests=0,ballots=0,market_credit=0,setup_observed=None)
