"""Read-only tests on a single wholly synthetic lot and its adverse variants."""
from hashlib import sha256
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import json,sys

HERE=Path(__file__).resolve().parent
LIVE=HERE.parents[2]
OP=LIVE/'operator'
FILES=('Plan.md','Owners.json','Handoffs.md','Review.md','row.py','verify.py','Result.json',
       'critic/challenge.py','critic/record.py','reversal/cash.py','reversal/revalue.py')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def pack(d):
    return (json.dumps(d,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def module(file):
    return run_path(str(HERE/(file+'.py')))


def sources():
    sealed=HERE.parent/'Release.json'
    assert digest(sealed)=='a2f710ff6eadc0d80e364acf4c4b836f85ad8d2292712fd3e42f0e0d4303df8f'
    fees=LIVE/'rent_gate'
    assert digest(fees/'Release.json')=='b73463a2b0bd0b6b305d9e43179ea0885086aad1f231f391304faa9a9eb8f3e5'
    assert digest(fees/'Trial.json')==json.loads((fees/'Release.json').read_bytes())['files']['Trial.json']
    pinned=json.loads((fees/'Trial.json').read_bytes())['files']
    assert digest(OP/'trial02.json')=='b730ee2beff8ba2f4b5ef48ea1a803f35bfad87aac26382e8862853cbb57bed0'
    trial=json.loads((OP/'trial02.json').read_bytes())
    for name in ('live/admission.py','live/preflight.py','live/book.py','live/orders.py',
                 'tests/test_account_costs.py','core/limits.py'):
        assert digest(OP/'trial02'/name)==trial[name]==pinned[name],name
    prior=LIVE.parent/'progress50/costs/round57/efficiency/return_floor.py'
    assert digest(prior)=='56ee346a794e5025f2ff7b6c6fe6d3de801cfca9b0cb14af8ef7d421b8dcc66e'
    return run_path(str(prior))['evaluate']


def scenarios(m,old):
    evaluate,fixture=m['evaluate'],m['fixture']
    base=fixture()
    first=evaluate(base)
    assert first['ledger']==dict(state='closed',remaining_usdc=7451269,
            remaining_native=9145525,locked=754475,paid_network=100000)
    assert first['comparison']['versus_hold']==first['comparison']['versus_eight']=='1/2'
    assert first['ceiling']['restore']==551269 and first['ceiling']['need_both']==481000
    assert first['reference']['need95']==515000 and first['reference']['fees']==40000
    assert first['ceiling']['fee_per_leg_micro_usd']=='3000'
    assert first['ceiling']['actual_fee'] is None
    assert first['ledger']['paid_network']+first['ledger']['remaining_native']+first['ledger']['locked']==base['native']
    rows={}
    for label,target,bridge in (('both_existing',0,0),('target_only',754475,0),
                                ('both_new',754475,754475)):
        case=dict(base,target=target,bridge=bridge,sale=None)
        out=evaluate(case)
        comp=old(dict(principal=500000,entry=50000,exit=50000,rent=target+bridge,
                      cap=620000,floor=420000,sol=F(60),usdc=F(1)))
        assert comp['need95']==out['ceiling']['need95']
        assert comp['required']==out['ceiling']['need_both']
        assert out['state']==('held' if bridge else 'open')
        rows[label]=dict(state=out['state'],**out['ceiling'])
    reverse=base['pair']['sell_min']
    gap=reverse*1000-500000000-(base['target']+100000)*60
    assert F(gap,1000)==F('-36268.5')
    best=m['MODEL']['upper'](500000)
    assert best==526472
    # This solves for the greatest lock permitting full cash replacement
    # at the given guarantee and unmodified rates. Do not count a deposit
    # again in the network fee or infer a different account requirement.
    max_locks=[]
    for back in (reverse,best):
        limit=(back-500000)*1000//60-100000
        for delta in (0,1):
            val=m['thresholds']('60','1',limit+delta,back,500000)
            assert val['opening'] and val['recovery'] and val['cap_ok']
            assert (val['restore']<=back)==(delta==0)
        max_locks.append(limit)
    assert max_locks==[150000,341200] and max_locks[1]<base['target']
    flat=evaluate(dict(base,pair=m['MODEL']['examples']()['flat_build'],sale=None))
    assert flat['state']=='held' and flat['ledger'] is None
    assert flat['ceiling']['recovery'] and flat['ceiling']['opening'] and not flat['reference']['meets']
    sale=base['sale']
    # The lowest quoted return guaranteeing 551269 at 75 bp is 555434.
    assert sale['quoted']==1+(sale['minimum']-1)*400//397
    minimum_spot=F(100*sale['quoted'],103*sale['units'])
    assert minimum_spot>1 and F(sale['spot'])>=minimum_spot
    # Repricing requires an independent mark. The original mark cannot support this sale.
    for price,passes in (('1',False),('1.05501119204522',False),('1.05501119204523',True)):
        try:
            v=evaluate(dict(base,sale=dict(sale,spot=price)))
            assert passes and v['state']=='closed'
        except ValueError:
            assert not passes
    # At $70 per SOL the same nominal $8 can look profitable while lagging a hold.
    changed=dict(sale,sol='70',quoted=503778,minimum=500000,spot='0.985')
    marked=evaluate(dict(base,sale=changed))
    assert F(marked['comparison']['versus_eight'])>0>F(marked['comparison']['versus_hold'])
    assert marked['comparison']['need_hold']==559814
    return dict(input=base,result=first,setup_comparisons=rows,flat_control=flat,
                max_new_lock_lamports_at_example=max_locks[0],
                max_new_lock_lamports_at_best_build=max_locks[1],
                best_possible_build_minimum=best,
                hypothetical_immediate_cash_gap_micro_usd=str(F(gap,1000)),
                minimum_later_spot_micro_usd_per_raw=str(minimum_spot),
                moved_SOL_example=dict(sale=changed,comparison=marked['comparison']))


def build():
    old=sources()
    m=module('row')
    counts=dict(cash=module('reversal/cash')['tests'](m['flow']),
                valuations=module('reversal/revalue')['tests'](m['revalue']),
                thresholds=module('critic/challenge')['tests'](m['thresholds']),
                records=module('critic/record')['tests'](m['evaluate'],m['fixture']))
    assert list(counts.values())==[69,22,102,29]
    return dict(verified_trades=0,live_authority=False,synthetic=True,checks=counts,
                **scenarios(m,old))


def release():
    return dict(files={k:digest(HERE/k) for k in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S, no arguments')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    result=build()
    assert pack(result)==(HERE/'Result.json').read_bytes()
    print('PASS synthetic only',result['checks'],'verified trades',result['verified_trades'])
