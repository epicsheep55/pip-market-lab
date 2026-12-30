"""Independent checks of optional stock evidence only. No loader, build, seal or provider calls."""
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import ast
import json

ENGINE=Path(__file__).resolve().parents[2]/'operator/stock_engine.py'
PIN='7e3644e9468def85c87f76bedd7258fb92dc5b925abf8c2b88800b1e3d53ecb2'
ROLE={'status':'exchange','close':'relative','benchmark':'relative',
      'book':'liquidity','cost':'expense','exit':'downside'}
NOW='2000-03-07T13:00:00Z'


def inspect_rules():
    raw=ENGINE.read_bytes()
    assert sha256(raw).hexdigest()==PIN
    tree=ast.parse(raw)
    functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    cases=[n for n in ast.walk(functions['load_cases']) if isinstance(n,ast.Call)
           and isinstance(n.func,ast.Name) and n.func.id=='Case']
    assert len(cases)==1 and ast.literal_eval(cases[0].args[-1])=={}
    summary=ast.unparse(functions['evaluate'])
    assert 'ready_to_trade=False' in summary and 'research_only=True' in summary and 'orders=0' in summary
    # Pin the whole file first. Lift just pure record checks without import-time operations.
    required={'Case','tident','need','amount','stamp','result','safe',*ROLE.values()}
    tree.body=[n for n in tree.body if (
        isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in required) or (
        isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None) in ('ISSUES','VALID'))]
    ns=dict(date=date,datetime=datetime,Decimal=Decimal,dataclass=dataclass)
    exec(compile(tree,'<isolated checks>','exec'),ns)
    return ns


def fixture(ns, country='IL'):
    key=[country,'synthetic','demo','artificial']
    identity=('country','venue','symbol','issuer_id' if country=='US'else 'figi')
    listing=dict(zip(identity,key,strict=True))
    c=ns['Case'](listing,({'category':'operations'},),(),{},NOW,NOW,{},'2000-03-06',True,{})
    evidence=dict(attested=True,key=key,source='fixture',published_utc=NOW,seen_utc=NOW)
    code='USD' if country=='US' else 'ILS'
    price=dict(evidence,currency=code,unit='major',price='102',prior='100',asof=c.latest_eligible,
               prior_asof='2000-03-03',actions_clear=True,adjacent=True,price_kind='close')
    c.market.update(close=price,benchmark=dict(price,price='101',benchmark_id='local-index'),
        book=dict(evidence,currency=code,unit='major',bid='100',ask='101',size='1'),
        status=dict(evidence,active=True,actions_clear=True,through=c.latest_eligible),
        cost=dict(evidence,complete=True,entry_usd='7.99',roundtrip_fee_usd='0.01'),
        exit=dict(evidence,venue_eligible=True,gap_scenario=True,size_check=True))
    return c


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    ns=inspect_rules()
    base=fixture(ns)
    def check(field, case=base, **edits):
        c=deepcopy(case)
        if field in c.market:
            c.market[field].update(edits)
        role=ROLE[field]
        return ns['safe']((c,(role,'probe',ns[role])))
    def state(field,case=base,**edits):
        return check(field,case,**edits)['state']

    blank=fixture(ns)
    blank.market.clear()
    missing={role:state(field,blank) for field,role in ROLE.items()}
    assert set(missing.values())=={'gap'}
    for c in (base,fixture(ns,'US')):
        assert '+1.00 percentage points' in check('close',c)['detail']
        for field in ROLE:
            assert state(field,c)==('checked' if field=='status' else 'context')
            for mutation in (dict(attested=1),dict(key=['wrong']),dict(source=None),dict(seen_utc=None),
                             dict(published_utc='2000-03-07T13:00:01Z'),dict(seen_utc='2000-03-07T13:00:01Z')):
                assert state(field,c,**mutation)=='gap'
    for field in ('close','benchmark'):
        for mutation in (dict(currency='USD'),dict(unit='minor'),dict(adjacent=1),dict(actions_clear=False),
                         dict(prior_asof='2000-03-02'),dict(asof='2000-03-03')):
            assert state(field,**mutation)=='stop'
        for x in ('0','-1','NaN','Infinity','1e2',True,None,''):
            assert state(field,price=x)=='gap'
    assert state('book',published_utc='2000-03-07T12:59:30Z')=='context'
    assert state('book',published_utc='2000-03-07T12:59:29.999999Z')=='stop'
    for mutation in (dict(bid='102'),dict(size='0'),dict(size=True),dict(currency='USD')):
        assert state('book',**mutation)=='stop'
    assert state('cost',roundtrip_fee_usd='0.01000000000000000000001')=='stop'
    assert state('cost',roundtrip_fee_usd='0')=='context'
    for x in ('-1','NaN','Infinity','1e-2',True,None,''):
        assert state('cost',roundtrip_fee_usd=x)=='gap'
    assert state('cost',complete=1)=='gap' and state('exit',venue_eligible=False)=='gap'

    # An accepted context is still advisory. These are failures of input discrimination.
    self_pair=deepcopy(base)
    self_pair.market['benchmark']=deepcopy(self_pair.market['close'])
    assert '+0.00 percentage points' in check('benchmark',self_pair)['detail']
    wrong_day=deepcopy(base)
    for k in ('close','benchmark'):
        wrong_day.market[k]['prior_asof']='!'
    old='1990-01-01T00:00:00Z'
    future='2000-03-07T13:00:00.0000001Z'
    accepted={
        'status_blank_source':state('status',source=' '),
        'status_boolean_source':state('status',source=True),
        'status_predates_through':state('status',published_utc=old),
        'status_late_100ns':state('status',seen_utc=future),
        'reference_price':state('close',price_kind='reference'),
        'price_before_session':state('close',published_utc=old),
        'self_benchmark':state('benchmark',self_pair),
        'invalid_prior_dates':state('close',wrong_day),
        'book_minor_unit':state('book',unit='agorot'),
        'book_without_exit_size':state('book',size='0.01',bid_size='0',ask_size='0'),
        'old_fee_observation':state('cost',published_utc=old),
        'entry_below_stated_minimum':state('cost',minimum_usd='9',entry_usd='0.000001'),
        'access_false_string':state('exit',venue_eligible='false'),
        'size_false_string':state('exit',size_check='false'),
        'empty_stress_description':state('exit',gap_scenario=' '),
    }
    assert all(v==('checked' if k.startswith('status_') else 'context') for k,v in accepted.items())
    return dict(engine=PIN,frozen_optional_fields=0,neutral_empty_roles=missing,
                synthetic_insufficient_evidence=accepted,common_rejections=72,
                at_30_seconds='context',past_30_seconds='stop',at_8_usd='context',
                above_8_usd='stop', orders=0, research_only=True)


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
