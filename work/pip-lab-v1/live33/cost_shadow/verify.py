"""Offline verification of a 0.50 USDC illustration, using staged sources and invented inputs."""
from decimal import Decimal as D
from hashlib import sha256
import contextlib
import io
import json
from pathlib import Path
import re
import runpy
import sys

ROOT=Path(__file__).resolve().parent
STAGE=ROOT.parent/'operator/trial01'
PRICES=tuple(map(D,('25','50','59','60','61.29','100','150','200','250','400','600')))
FEES=('fixed_2c','fixed_3c','cap_50k')
DEPOSITS={'none':0,'new_165':754475,'new_170':767350,'new_165_plus_165':1508950,
          'new_170_plus_165':1521825,'limit_only':5000000,'unknown':None}


def read(path):
    return json.loads(path.read_bytes())


def pin(path):
    return sha256(path.read_bytes()).hexdigest()


def assess():
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
    stage=read(STAGE.with_suffix('.json'))
    extras=('docs/DESIGN.md','tests/test_account_costs.py','core/quote_monitor.py')
    pins={p:pin(STAGE/p) for p in extras}
    assert all(stage[p]==v for p,v in pins.items())
    src=read(ROOT/'residual/Sources.json')
    assert all(stage[n]==meta['sha256'] for n,meta in src['staged_files'].items())
    with contextlib.redirect_stdout(io.StringIO()):
        for script in ('residual/source.py','critic/verify.py'):
            runpy.run_path(str(ROOT/script),run_name='__main__')
    shadow=runpy.run_path(str(ROOT/'estimate.py'))['shadow']
    pair=dict(complete=True,entry_raw=500000,returned=490000,entry_at=992,exit_at=998,rate=D(1))
    data=[]
    for p in PRICES:
        mark=dict(source='Kraken',sol=p,usdc=D(1),received=990,server=990,age=0)
        example=shadow(1000,pair,mark,None)
        assert example['mark'] and example['pair'] and not example['live']
        assert example['actual_fee'] is example['actual_rent'] is example['actual_recovery'] is None
        options=example['estimates']
        assert all(v['loss_now'] is None and v['initial'] is None for v in options.values())
        fees=[options[mode]['fees'] for mode in FEES]
        assert fees[:2]==[D('.04'),D('.06')]
        base=options['cap_50k']
        exact=p*D('.00005')
        assert exact<=base['leg']<exact+D('.0001')
        booking={}
        for label,deposit in DEPOSITS.items():
            views=shadow(1000,pair,mark,deposit)['estimates']
            cost=views['cap_50k']
            if deposit is not None:
                assert cost['loss_if_recovered']==base['loss_before_rent']
                assert cost['loss_now']==base['loss_before_rent']+p*deposit/10**9
                assert cost['prefund']-cost['gross']==cost['loss_now']
            booking[label]={k:cost[k] for k in ('rent_usd','initial','prefund','loss_now','loss_if_recovered')}
        interval=example['conditional_cap_loss_usd']
        assert interval['no_setup']==booking['none']['loss_now']
        assert interval['maximum_setup']==booking['limit_only']['loss_now']
        data.append(dict(sol_usd=p,raw_50k_per_leg=exact,rounded_per_leg=base['leg'],
                         pair_fees=fees,pre_setup_losses=[options[m]['loss_before_rent'] for m in FEES],
                         cap_pair_fee_pct=100*base['fees']/D('.50'),setup=booking))

    timing=read(ROOT/'residual/Timing.json')
    assert timing['timing_sha256']==pin(ROOT/'residual/timing.py')
    assert timing['estimate_sha256']==pin(ROOT/'estimate.py')
    tests=runpy.run_path(str(ROOT/'residual/timing.py'))
    assert tests['audit'](shadow)==timing['checks']
    for _,clock,m,q,expected in tests['cases']():
        observation=shadow(clock,q,m)
        if not expected[0]:
            assert observation['estimates']['cap_50k']['fees'] is None
        if not expected[1]:
            assert observation['conditional_cap_loss_usd'] is None
            for v in observation['estimates'].values():
                for col in ('debit','gross','initial','prefund','after_fees','loss_before_rent','loss_now'):
                    assert v[col] is None
    # Check the pair-only timeout separately. When synchronised, the 30s mark is stricter.
    paired=runpy.run_path(str(ROOT/'estimate.py'))['simultaneous']
    assert paired(1052,pair,mark) and not paired(1053,pair,mark)
    assert not shadow(1052,pair,mark)['pair']
    for malformed in (True,'0',0.0,-1,5000001):
        assert shadow(1000,pair,mark,malformed)['estimates']['cap_50k']['loss_now'] is None
    for option in data:
        assert option['pre_setup_losses']==[D('.01')+fee for fee in option['pair_fees']]
    accounting=read(ROOT/'critic/Check.json')['checks']
    assert len(data)==11 and accounting['valid']==1042 and timing['checks']['passed']==50
    return dict(scope='Offline synthetic simultaneous route comparison',source_files=pins,
                source_audit=pin(ROOT/'residual/Sources.json'),arithmetic_audit=pin(ROOT/'critic/Check.json'),
                freshness_audit=pin(ROOT/'residual/Timing.json'),arithmetic_cases=accounting['valid'],
                malformed_rejected=accounting['invalid'],clock_cases=timing['checks'],
                quote=pair,mark_clock=dict(now=1000,received=990,server=990,age=0),
                units='USD unless otherwise indicated. No real receipts.',fee_order=FEES,
                setup_lamports=DEPOSITS,grid=data,invalid_or_missing=shadow(1000),
                observed_network_fee=None,observed_deposit=None,observed_recovery=None,
                actual_quotes=0,actual_sales=0,changes_to_votes=False,trade_output=False)


def pack(obj):
    return (json.dumps(obj,indent=2,default=str,ensure_ascii=True)+'\n').encode()


def release():
    source=assess()
    report=(ROOT/'Review.md').read_text(encoding='utf8')
    assert '\ufffd' not in report
    for v in source['grid']:
        row=(f"| ${v['sol_usd']} | {v['rounded_per_leg']*100:.2f}¢ | {v['pair_fees'][2]*100:.2f}¢ | "
             f"{v['cap_pair_fee_pct']:.2f}% | {v['pre_setup_losses'][2]*100:.2f}¢ |")
        assert row in report,row
    p=source['grid'][5]
    assert p['sol_usd']==100 and p['pre_setup_losses']==[D('.05'),D('.07'),D('.02')]
    for line in report.splitlines():
        for link in re.findall(r'\]\(([^)]+)\)',line):
            assert link=='Result.json' or (ROOT/link).is_file()
    roster=read(ROOT/'Owners.json')
    assert len(roster)==3 and {x['id'] for x in roster}=={'ideas','critic','residual'}
    assert len({o['file'] for o in roster})==3 and all((ROOT/o['file']).is_file() for o in roster)
    source['files']={p.relative_to(ROOT).as_posix():pin(p) for p in sorted(ROOT.rglob('*'))
                     if p.is_file() and p.name!='Result.json'}
    return pack(source)


if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=1:
        raise SystemExit('Use Python 3.12 -B -I -S live33/cost_shadow/verify.py')
    assert release()==(ROOT/'Result.json').read_bytes()
    print('Verified 11 SOL marks, 1042 exact cases, 44 malformed inputs, 50 clock cases and paired quote boundaries.')
