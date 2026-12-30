"""Read-only arithmetic parity with isolated admission predicates. No actual book."""
import ast
import __future__
from decimal import Decimal, ROUND_CEILING, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace


def _load(model):
    trade, balance = model['TERMS']['_staged']()
    root = Path(__file__).resolve().parents[3]/'operator/trial02'
    files = json.loads(root.with_suffix('.json').read_bytes())
    def tree(item):
        raw=(root/item).read_bytes()
        assert sha256(raw).hexdigest()==files[item]
        return ast.parse(raw)
    pre=tree('live/preflight.py')
    limits={n.targets[0].id:n.value.value for n in pre.body if isinstance(n,ast.Assign)
            and ast.unparse(n.targets[0]) in ('GAS_RESERVE','FEE_CAP','RENT_CAP')}
    assert limits==dict(GAS_RESERVE=1000000,FEE_CAP=50000,RENT_CAP=5000000)
    scope=dict(limits,D=Decimal,ROUND_CEILING=ROUND_CEILING,localcontext=localcontext,
               number=trade.number,limits_for=trade.limits_for,BALANCE=balance,
               TP1='TP1',TP2='TP2')
    names={'Blocked','require','_profile','_entry_rates','_amount','check_debit'}
    nodes=[n for n in tree('live/admission.py').body if getattr(n,'name',None) in names
           or isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='(MICRO, LAMPORTS)']
    assert len(nodes)==len(names)+1
    exec(compile(ast.Module(nodes,[]),'admission predicates','exec',
                 flags=__future__.annotations.compiler_flag),scope)
    return scope


def tests(model, cases):
    s=_load(model)
    outcomes=[]
    for name in ('small','middle'):
        row=cases[name]
        p=row['amount']
        def view(sol):
            return dict(risk_mode=s['BALANCE'], budget=10., capital=8., capital_exact='8.00',
                        equity=8., cash=7.40, funded=True, halt_policy='no_pause',
                        halt_until=0, positions=[], armed=False, connected=False,
                        authorized=False, pending=False, sol_price=float(sol))
        def check(rent, native, tokens, minimum):
            inert=dict(view(row['sol_usd']),lamports=native)
            value=SimpleNamespace(action='BUY',buy=True,price=1.,raw=p)
            try:
                s['check_debit'](SimpleNamespace(snapshot=lambda:inert),value,6,tokens,
                                 50000,rent,1.,reverse_minimum=minimum)
            except s['Blocked'] as exc:
                return str(exc)
            return ''
        cost=model['project'](row)['ceiling']
        max_open=cost['opening_room_lamports']
        for rent in (max_open,max_open+1):
            tested=model['project'](dict(row,rent=rent))['ceiling']
            reason=check(rent,1200000+rent,row['buy_min'],row['sell_min'])
            assert tested['opening_ok']==(rent==max_open)==(not reason)
            if reason:
                assert 'hard stop' in reason
            outcomes.append(1)
        for native in (1199999,1200000):
            reason=check(0,native,row['buy_min'],row['sell_min'])
            assert (not reason)==(native==1200000)
            if reason:
                assert 'reserved exit fees' in reason
            outcomes.append(1)
        for back in (cost['need95']-1,cost['need95']):
            lot=p*98//100
            tested=model['project'](dict(row,buy_min=lot,sell_in=lot,rent=0,sell_min=back))
            reason=check(0,1200000,lot,back)
            assert tested['ceiling']['risk_ok']==(back==cost['need95'])==(not reason)
            if reason:
                assert '95%' in reason
            outcomes.append(1)
        for sol,rate,reserve in (('60','1',1508950),('60','1',3283334),
                                 ('60','1.005',1508950),('60','0.995',1508950),
                                 ('79.2','1',1508950),('79.21','1',1508950)):
            expected=model['OLD']['size'](p,sol,rate,reserve)
            try:
                first=s['_amount'](p/1000000,view(sol),float(rate))
            except s['Blocked'] as exc:
                assert not expected['full_gate'] and 'minimum ticket' in str(exc)
            else:
                refine=p>=(first+1)*Decimal(rate)
                final=s['_amount'](p/1000000,view(sol),float(rate),rent=reserve) if refine else first
                assert first==expected['preliminary'] and refine==expected['refine'] and final==expected['raw']
            outcomes.append(1)
    return len(outcomes)
