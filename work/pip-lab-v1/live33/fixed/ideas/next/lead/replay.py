"""One declared synthetic reference case only. Pure arithmetic. No vote overrides."""
import ast
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[2]
STAGE=FIXED.parent/'operator/trial02'
MODEL=FIXED/'costs/next/row.py'
assert sha256(MODEL.read_bytes()).hexdigest()=='d0b376c4df3c8c66daace372b51030ecaea61420f1ea68f979d0107143b481d4'
COST=run_path(str(MODEL))


def _barriers():
    # Extract only the four numeric functions and their immutable action names.
    path=STAGE/'live/book.py'
    assert sha256(path.read_bytes()).hexdigest()==json.loads(STAGE.with_suffix('.json').read_bytes())['live/book.py']
    tree=ast.parse(path.read_bytes())
    names={'_cost','_value','_signal','_exit_units'}
    defs=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in defs}==names
    env={'D':D}
    for n in tree.body:
        if isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) in ('(TP1, TP2)','STOPS'):
            env.update(dict(zip(('TP1','TP2'),ast.literal_eval(n.value))) if isinstance(n.targets[0],ast.Tuple)
                       else {'STOPS':ast.literal_eval(n.value)})
    assert env['TP1']=='TAKE_PROFIT_1' and 'HARD_STOP' in env['STOPS']
    exec(compile(ast.Module(defs,[]),'trial02 numeric lot checks','exec'),env)
    return env['_signal'],env['_exit_units']


signal,exit_units=_barriers()


def synthetic():
    fixture=COST['fixture']()
    later=fixture.pop('sale')
    return dict(review=dict(fixture,sale=None,due_at=7312),purchase=dict(at=111,units=511138,spent=500000),
                checks=[dict(at=3711,spot='1',sale=None),
                        dict(at=7311,spot='1.087',sale=dict(later,at=7312))])


def same(a,b):
    # Fixed synthetic schema. Reject extra fields and bool/int aliasing.
    return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)


def _run(record):
    template=synthetic()
    initial=dict(state='held',reason='unmatched_or_missing',units=0,ledger=None,comparison=None)
    if (type(record) is not dict or record.keys()!=template.keys()
            or not same(record['review'],template['review'])
            or not same(record['purchase'],template['purchase'])):
        return initial
    base=record['review']
    buy=record['purchase']
    assert base['entry_at']<=base['reverse_at']<=base['review_at']<buy['at']
    assert base['pair']['size']==buy['spent'] and base['pair']['buy_min']==buy['units']
    original=COST['evaluate'](base)
    if original['state']!='open':
        return dict(initial,reason='cost_hold')
    exact=F(original['ceiling']['entry_micro_usd'])/1_000_000
    basis=D(exact.numerator)/exact.denominator
    lot=dict(basis=str(basis),raw=buy['units'],original=buy['units'],tier=0,decimals=6)
    opened=dict(state='open',units=buy['units'],ledger=original['after_entry'],comparison=None)
    checks=record['checks']
    if type(checks) is not list:
        return dict(opened,reason='missing_marks')
    for index in range(2):
        clock=buy['at']+3600*(index+1)
        mark=checks[index] if len(checks)>index else None
        if (type(mark) is not dict or mark.keys()!={'at','spot','sale'}
                or type(mark['at']) is not int or mark['at']!=clock):
            return dict(opened,reason='missing_or_late_mark')
        try:
            COST['_spot'](mark['spot'])
        except ValueError:
            return dict(opened,reason='invalid_mark')
        barrier=signal(dict(lot,price=mark['spot']))
        if barrier and exit_units(lot,barrier)!=lot['raw']:
            return dict(opened,reason='partial_sale_required',at=clock,
                        required_units=exit_units(lot,barrier))
        if not barrier and index==0:
            if mark['sale'] is not None:
                return dict(opened,reason='unscheduled_sale')
            continue
        assert barrier in (None,'HARD_STOP')
        event=barrier or 'TWO_HOUR_COMPARISON'
        sale=mark['sale']
        due=clock+1
        if sale is None:
            return dict(opened,reason='missing_sale',at=clock,event=event)
        if type(sale) is not dict or sale.keys()!=template['checks'][1]['sale'].keys():
            return dict(opened,reason='invalid_sale',at=clock,event=event)
        try:
            if sale['sol']!='60' or sale['rate']!='1':
                raise ValueError('only the named comparator')
            COST['_spot'](sale['spot'])
            # A rebound or new barrier changes the decision before any booking.
            if signal(dict(lot,price=sale['spot']))!=barrier:
                return dict(opened,reason='barrier_changed',at=clock,event=event)
            settled=COST['evaluate'](dict(base,due_at=due,sale=sale))
        except (TypeError,ValueError,ArithmeticError):
            return dict(opened,reason='invalid_sale',at=clock,event=event)
        assert settled['state']=='closed' and settled['after_entry']==opened['ledger']
        return dict(state='closed',units=0,reason=event,at=clock,settled_at=due,
                    ledger=settled['ledger'],comparison=settled['comparison'])
    raise AssertionError('Unreachable')


def replay(record):
    with localcontext() as ctx:
        ctx.prec=96
        result=_run(record)
    return dict(authorized_purchases=0,authorized_sales=0,credit=0,hypothetical=result)
