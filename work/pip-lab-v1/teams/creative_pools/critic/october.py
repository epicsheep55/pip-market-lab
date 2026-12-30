"""Separate historical setup check. No order or event data exported."""
from decimal import Decimal as D, ROUND_CEILING
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
assert sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated
assert __debug__ and sys.dont_write_bytecode


def read(path):
    return json.loads(path.read_bytes())


def usd(money):
    return format(D(money)/10**6,'.6f')


def convert(mark, amount):
    divisor=10**9
    integer=(mark*amount+divisor-1)//divisor
    alternative=(D(mark)/divisor*amount).to_integral_value(rounding=ROUND_CEILING)
    assert alternative == integer
    return integer


def attempt(target, bridge, fee, installed):
    # A denied opening does not grant storage to the next purchase.
    balance=8_000_000
    locks=0
    paid=0
    attempts=[]
    for _ in range(3):
        setup=target+(0 if installed else bridge)
        budget=620_000+2*fee+setup
        attempts.append(usd(budget))
        if budget<=800_000 and balance>=budget:
            if not installed:
                locks+=1
                installed=True
            paid+=1
            balance-=budget-fee
    return dict(estimated_reserve_usd=attempts, purchases=paid, bridge_debits=locks,
                cash_after_hypothetical_buys_usd=usd(balance))


def check(phase,mark):
    frozen=read(HERE.parent/(phase+'.json'))
    assert frozen['context']['chosen']==3
    fee=convert(mark,50_000)
    gate=400_000+convert(mark,5_050_000)
    assert gate==frozen['admission']['minimum_required'] and gate>800_000
    result=dict(provisional_minimum_usd=usd(gate), admitted=0)
    for label,rate in [('October',5080),('December',2575)]:
        target=convert(mark,(170+128)*rate)
        bridge=convert(mark,(165+128)*rate)
        new=attempt(target,bridge,fee,False)
        reuse=attempt(target,bridge,fee,True)
        assert reuse['purchases']==3 and reuse['bridge_debits']==0
        if label=='October':
            assert new['purchases']==new['bridge_debits']==0
            assert len(set(new['estimated_reserve_usd']))==1
            assert new['cash_after_hypothetical_buys_usd']=='8.000000'
        else:
            assert new['purchases']==3 and new['bridge_debits']==1
            # Compare amounts only with the original hypothetical setup ledger.
            checked=0
            for config in frozen['conditional']:
                if config['setup']!='new':
                    continue
                for case in config['cases']:
                    for variant in ('clock','separate'):
                        rows=case[variant]['rows']
                        assert len(rows)==3 and all(x['target']==target and x['buy_fee']==fee for x in rows)
                        assert sum(x['bridge'] for x in rows)==bridge
                        assert sorted(usd(x['reserved']) for x in rows)==sorted(new['estimated_reserve_usd'])
                        checked+=1
            assert checked>0
        result[label]=dict(target_usd=usd(target),bridge_usd=usd(bridge), both_new=new,
                           existing_bridge_new_targets=reuse)
    return result


marks={'opening':read(LAB/'opening_trial/Replay-2.json')['results']['prices'][0],
       'late':int(D(str(read(LAB/'pump_trial/Marks.json')['marks']['buy']['price']))*10**6)}
summary={phase:check(phase,mark) for phase,mark in marks.items()}
assert summary['late']['October']['both_new']['estimated_reserve_usd'][0]=='0.946609'
data=(json.dumps(summary,indent=2,sort_keys=True)+'\n').encode()
out=HERE/'October.json'
if out.exists():
    assert data==out.read_bytes()
else:
    with out.open('xb') as f:
        f.write(data)
print('Both historical rates and all hypothetical purchase checks reconciled.')
