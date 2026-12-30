"""Reproduce offline from sealed public calculation code and fictitious rows."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
FILES=('Plan.md','Review.md','Input.md','Handoffs.md','Owners.json','project.py','guards.py',
       'reversal/terms.py','reversal/exit.py','critic/audit.py','critic/hold.py',
       'verify.py','Examples.json','Result.json')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def pack(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def load(name):
    return run_path(str(HERE/(name+'.py')))


def fixtures(model):
    def base(p,depth):
        pair=model['OLD']['flat'](p)
        return dict(bound=True, amount=p, buy_min=pair['buy_min'], sell_in=pair['sell_in'],
                    sell_min=pair['sell_min'], btc_change_pct='0', sol_change_pct='0',
                    volatility_pct='5', liquidity_usd=depth, sol_usd='60', usdc_usd='1',
                    reserve=1508950, rent=754475, spot_usd='1',token_decimals=6)
    small=base(400000,'30000')
    middle=base(600000,'50000')
    return dict(small=small,middle=middle,
                bumped=dict(small,liquidity_usd='100000',volatility_pct='13'),
                public_only={k:v for k,v in middle.items() if k not in ('reserve','rent')},
                bridge=dict(middle,rent=1508950),
                next_lamport=dict(middle,reserve=3283334),
                top=base(800000,'100000'),
                rounding=dict(middle,sol_usd='59.6601',buy_min=588000,
                              sell_in=588000,sell_min=575967,rent=0))


def run():
    assert digest(HERE/'Plan.md')=='a5a2c764dcbdaffaff643d564eca943ace4b2fa45ee104cf5b2b8b9fd0a7e0a8'
    assert digest(HERE.parent/'Release.json')=='2242369d65777cdd944c70ce4edd988957e29c6422036bf2f8c1331795461e32'
    m=load('project')
    cases=fixtures(m)
    before=pack(cases)
    result={k:m['project'](r) for k,r in cases.items()}
    assert before==pack(cases)
    for name,out in result.items():
        assert not out['live_authority'] and out['verified_trades']==0
        assert all(out[k] is None for k in ('actual_fee','actual_rent','actual_profit','eligibility'))
        if out['status']=='hold':
            assert out['reasons'] and out['later'] is None
        else:
            assert out['status']=='conditional' and out['sizing']['same']
            assert out['later']['observed_sale'] is None
            assert out['ceiling']['need_cash']==out['later']['need_if_rates_unchanged_no_new_setup']
    assert result['top']['reasons']==['no_public_top_tier_and_fee_exceeds_cap']
    assert m['cash'](800000,'60','1',0,800000)['room_lamports']==-50000
    assert result['bumped']['reference']['need95']==440000
    for name,gas,net,need,cap in (('small',420000,386000,451269,832352),
                                  ('middle',610000,576000,651269,1302941)):
        x=result[name]
        assert x['reference']['need95']==gas and x['reference']['risk_ok'] is False
        assert x['ceiling']['risk_ok'] and not x['ceiling']['restores']
        assert x['ceiling']['need95']==net and x['ceiling']['need_cash']==need
        assert x['ceiling']['opening_room_lamports']==cap
    public=result['public_only']
    assert public['reasons']==['missing_reserve','missing_deposit']
    assert public['ceiling']['need_cash'] is None and public['ceiling']['risk_ok']
    bridge=result['bridge']
    assert bridge['ceiling']['cap_ok'] and bridge['reasons']==['opening_stop']
    assert result['next_lamport']['sizing']['raw']==599999
    assert result['next_lamport']['reasons']==['fresh_pair_required']
    assert result['rounding']['rounded_plan']['need95']==576000
    assert result['rounding']['ceiling']['need95']==575967
    assert result['rounding']['ceiling']['risk_ok'] and not result['rounding']['rounded_plan']['risk_ok']
    # Missing first-leg or valuation evidence must leave the entire claim on hold.
    for k in m['CORE']:
        assert m['project']({key:v for key,v in cases['middle'].items() if key!=k})['status']=='hold'
    for values in (dict(token_decimals=7),dict(spot_usd='1.06'),
                   dict(liquidity_usd='24999'),dict(reserve=754474),dict(sol_usd='79.21')):
        assert m['project'](dict(cases['small'],**values))['status']=='hold'
    checks={'planner':m['TERMS']['tests'](),
            'later':load('reversal/exit')['tests'](m['later']),
            'cash':load('critic/audit')['tests'](m['cash']),
            'binding':load('critic/hold')['tests'](m['project']),
            'admission':load('guards')['tests'](m,cases)}
    assert list(checks.values())==[33,14,81,42,24]
    return cases,dict(synthetic=True,actual_pairs=0,verified_trades=0,live_authority=False,
                      projections=result,checks=checks)


def release():
    return dict(files={name:digest(HERE/name) for name in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.no_site and sys.flags.isolated and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S verify.py')
    assert (HERE/'Release.json').read_bytes()==pack(release())
    inputs,outputs=run()
    assert (HERE/'Examples.json').read_bytes()==pack(inputs)
    assert (HERE/'Result.json').read_bytes()==pack(outputs)
    print('Verified eight synthetic cases, 170 contributor checks and 24 staged admission checks. Zero trades.')
