"""Dollar-only independent affordability exercise. No imported project code."""
import ast
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
from itertools import product
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
assert sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
assert sys.dont_write_bytecode and __debug__
assert hashlib.sha256((HERE.parent/'Plan.md').read_bytes()).hexdigest() == (
    '65bec34687353a915928bff25fe03a66e61b0ff5af8085f604046026696d9584')
UNIT = D('0.000001')
SOL_UNIT = D('0.000000001')
CASH = D(8)
CAP = CASH / 10
P = D('.62')
STOP = D('.85')
MAX = D('.97')
RET = D('.95')


def down(v):
    return v.quantize(UNIT, rounding=ROUND_FLOOR)


def up(v):
    return v.quantize(UNIT, rounding=ROUND_CEILING)


def d(v):
    return format(v,'f')


# Parse only the archived cost literals, without importing or executing any study.
source = ast.parse((LAB/'teams/pump_admission/bounds.py').read_bytes())
wanted = {'RENT','CASES','(CAP, MINIMUM, FEE, INITIAL_RENT)'}
constants = {ast.unparse(x.targets[0]): ast.literal_eval(x.value) for x in source.body
             if isinstance(x,ast.Assign) and ast.unparse(x.targets[0]) in wanted}
cap, old_floor, unit_fee, rent_cap = constants['(CAP, MINIMUM, FEE, INITIAL_RENT)']
assert cap*UNIT == CAP and old_floor*UNIT == D('.42')
assert constants['CASES']['standard'][1] == unit_fee
FEE = unit_fee*SOL_UNIT
TEMP = rent_cap*SOL_UNIT
RENT = {k:v*SOL_UNIT for k,v in constants['RENT'].items()}
marks = {
    'early': D(json.loads((LAB/'opening_trial/Replay-2.json').read_bytes())['results']['prices'][0])*UNIT,
    'late': D(str(json.loads((LAB/'pump_trial/Marks.json').read_bytes())['marks']['buy']['price'])),
}
assert list(marks.values()) == [D('104.22'),D('105.28')]


def admission(px):
    charge = px*FEE
    reserve = (FEE+TEMP)*px
    gate = {}
    for label,q in [('minimum',D('.40')),('prior_profile',D('.42')),('ticket',P)]:
        boundary = (CAP-q)/(FEE+TEMP)
        assert q+reserve > CAP
        assert q+(FEE+TEMP)*down(boundary) <= CAP < q+(FEE+TEMP)*(down(boundary)+UNIT)
        gate[label] = dict(required_usd=d(q+reserve), fits=False,
                           highest_sol_usd_whole_microdollar=d(down(boundary)))
    mark_cap = MAX*P-charge
    max_basis = mark_cap/STOP
    max_whole = up(max_basis)-UNIT
    assert STOP*max_whole < mark_cap <= STOP*(max_whole+UNIT)
    required = RET*P+2*charge
    assert up(required) >= required > up(required)-UNIT
    entries = {}
    for name,deposit in [('reuse',D(0)),('small',RENT[165]),('extended',RENT[170]),
                         ('small_and_bridge',RENT[165]*2),('extended_and_bridge',RENT[170]+RENT[165])]:
        cost = P+(FEE+deposit)*px
        upper_px = (MAX-STOP)*P / (FEE+STOP*(FEE+deposit))
        highest_px = up(upper_px)-UNIT
        assert (mark_cap > STOP*cost) == (name=='reuse')
        ok = lambda m: MAX*P-FEE*m > STOP*(P+(FEE+deposit)*m)
        assert ok(highest_px) and not ok(highest_px+UNIT)
        entries[name]=dict(debit_usd_exact=d(cost), below_debit_limit=cost<=CAP,
                           isolated_stop_possible=ok(px),
                           highest_sol_usd_stop_alone_whole_microdollar=d(highest_px))
    return dict(provisional_usd=d(reserve), max_principal_usd=d(down(CAP-reserve)),
                checks=gate, admitted_buys=0, remaining_cash_usd=d(CASH),
                maximum_initial_net_mark_usd=d(mark_cap),
                largest_debit_usd_passing_strict_stop_whole_microdollar=d(max_whole),
                minimum_immediate_reverse_usd=d(up(required)),
                later_tests_alone=entries)


def allocations(px):
    fee = up(FEE*px)
    bridge = up(RENT[165]*px)
    setups = {'none':D(0), 'small':up(RENT[165]*px), 'extended':up(RENT[170]*px)}
    bounds, checks = [], 0
    for scenario in product(setups, repeat=3):
        # 'none' is a failed entry, not a purchased target with a waived deposit.
        selected = [t for t in scenario if t!='none']
        deposits = sum((setups[t] for t in selected),start=D(0))
        if selected:
            deposits += bridge
        cost = D(0)
        for k,target in enumerate(selected):
            basis = P+fee+setups[target]+(bridge if k==0 else 0)
            assert basis + fee <= CAP and CASH-cost >= basis+fee
            assert (STOP * basis >= P) == (k == 0)
            cost += basis+fee
        assert cost == len(selected)*(P+2*fee)+deposits
        if len(selected)==3:
            bounds.append(cost)
        checks += 1
    assert checks == 27 and len(bounds)==8
    rows={}
    for kind in setups:
        setup = setups[kind]
        first = P+fee+setup+(bridge if setup else 0)
        later = P+fee+setup
        deposits = 3*setup+(bridge if setup else 0)
        rows['reuse' if kind=='none' else kind] = dict(
            first_debit_usd=d(first),other_debit_usd=d(later),
            first_reserve_usd=d(first+fee),other_reserve_usd=d(later+fee),
            first_stop_at_or_below_usd=d(STOP*first),other_stop_at_or_below_usd=d(STOP*later),
            first_min_gross_profit_sale_usd=d(first+fee+UNIT),
            other_min_gross_profit_sale_usd=d(later+fee+UNIT),
            all_deposits_usd=d(deposits), remaining_cash_after_three_buys_usd=d(CASH-first-2*later),
            three_buy_and_sale_reserve_usd=d(first+2*later+3*fee))
    return dict(combinations=checks, network_each_usd=d(fee),shared_once_usd=d(bridge),
                cheapest_new_targets_usd=d(min(bounds)), largest_new_targets_usd=d(max(bounds)),
                hypothetical_triples=rows)


result = dict(one_order_limit_usd=d(CAP), three_principals_usd=d(3*P),
              profiles={k:dict(admission=admission(v), conditional=allocations(v)) for k,v in marks.items()})
data = (json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
out = HERE/'Opening.json'
if out.exists():
    assert data == out.read_bytes()
else:
    with out.open('xb') as f:
        f.write(data)
print('Opening arithmetic reconciled for both intervals and all hypothetical account combinations.')
