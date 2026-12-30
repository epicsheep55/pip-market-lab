"""Run the seven staged test bodies with inert imports and no application, event loop or client."""
import ast
from collections import namedtuple
from hashlib import sha256
from pathlib import Path
from types import ModuleType,SimpleNamespace as NS

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]/'operator'
PINS={
    'trial03':'08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107',
    'trial04':'52456de567be627adaf8942f4c05c880bbacb1c9665d7ce2e88b8a6a6e9c148f'
}
TEST='902010b702180a205d09be3d5841405f4c905b7241c1ccc7402230b4a2d9e57b'

class Unavailable(Exception):pass

def get(path,pin):
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==pin
    return ast.parse(raw.decode('utf8'))

def run_sync(coro):
    try:
        try:coro.send(None)
        except StopIteration as exit:return exit.value
        raise AssertionError('test attempted real asynchronous work')
    finally:coro.close()

def harness(name):
    q=ModuleType('inert')
    def no_call(*a,**kw):raise AssertionError('unmocked call')
    q.__dict__.update(Unavailable=Unavailable,_COOL={},USDC='synthetic-usdc',_GAP=2.1,
        _Pace=lambda:NS(due=0.,reference_until=0.),time=None,asyncio=None,_request=no_call,_route=no_call,
        route_preview=NS(BUILD='synthetic-preview',params=lambda *args:{'synthetic':True}))
    tree=get(ROOT/name/'data/entry_quotes.py',PINS[name])
    functions=[node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))
               and node.name in ('_leg','_raw','_reference_check')]
    assert len(functions)==3 and not any(isinstance(n,(ast.Import,ast.ImportFrom)) for n in ast.walk(ast.Module(functions,[])))
    mod=ast.Module(ast.parse('from __future__ import annotations').body+functions,[])
    exec(compile(mod,'<isolated leg>','exec'),q.__dict__)
    tests=get(ROOT/'trial04/tests/test_reference_wake.py',TEST)
    imports=[n.module for n in tests.body if isinstance(n,ast.ImportFrom)]
    assert set(imports)=={'types','unittest.mock','core.models','data'}
    tests.body=[n for n in tests.body if not (isinstance(n,ast.ImportFrom) and n.module in ('core.models','data'))]
    env={'q':q,'Candidate':namedtuple('Candidate','mint symbol price observed_at quote_mint'),
         'Plan':namedtuple('Plan','amount slip'),'__name__':'wake_control'}
    exec(compile(tests,'<focused cases>','exec'),env)
    return q,env

def focused(name):
    q,t=harness(name)
    suite=t['GuardedWake']
    names=sorted(k for k in vars(suite) if k.startswith('test_'))
    assert len(names)==7
    failures=[]
    for key in names:
        try:run_sync(getattr(suite(key),key)())
        except AssertionError:failures.append(key)
    return dict(test_bodies=len(names),passed=len(names)-len(failures),failed=failures)

def verify():
    if not __debug__:raise RuntimeError('assertions required')
    before,after=[focused(key) for key in PINS]
    assert before['failed']==['test_no_request_during_new_cooldown','test_one_refusal_stops_the_read',
                              'test_two_early_returns_with_progress']
    assert after['passed']==7
    _,old=harness('trial03')
    _,new=harness('trial04')
    first=run_sync(old['run']())
    current=run_sync(new['run']())
    assert first['why']=='reference pacing incomplete' and first['sent']==[]
    assert current['sent']==[2115625] and current['proof_us']==[2115625,2115625]
    assert current['wait_us']==[2100000,6000,17625]
    schedules={
        'second_on_time':dict(wakes=(6,0)),
        'nominal_tick_too_small':dict(wakes=(6,2,1),resolution=1e-7),
        'additional_sleep_overshoot':dict(wakes=(6,2,-25),until=2.12),
        'third_wake_proof_due':dict(wakes=(6,2,0),valid_for=2.11),
        'zero_progress':dict(wakes=(6,6)),
        'deadline_equals_due':dict(wakes=(6,),until=2.1),
        'deadline_slack':dict(wakes=(6,2,0),until=2.104),
        'on_time_proof_denied':dict(wakes=(0,),passing=False),
        'new_cooldown':dict(wakes=(6,2,0),rate_limited=True),
        'reader_denies':dict(wakes=(6,2,0),denied=True)
    }
    extras={k:run_sync(new['run'](**kwargs)) for k,kwargs in schedules.items()}
    assert extras['second_on_time']['sent']==[2100000]
    assert extras['nominal_tick_too_small']['why']==extras['zero_progress']['why']=='reference pacing incomplete'
    assert extras['additional_sleep_overshoot']['why']==extras['deadline_equals_due']['why']=='deadline'
    assert extras['third_wake_proof_due']['why']==extras['on_time_proof_denied']['why']=='expired market evidence'
    assert len(extras['zero_progress']['wait_us'])==2
    assert extras['deadline_slack']['sent']==[2102000]
    assert extras['new_cooldown']['why']=='on cooldown'
    assert extras['reader_denies']['why']=='refused' and len(extras['reader_denies']['sent'])==1
    assert all(len(x['wait_us'])<=3 and len(x['sent'])<=1 for x in extras.values())
    assert all(not x['sent'] for k,x in extras.items() if k not in ('reader_denies','second_on_time','deadline_slack'))
    return dict(control=before,amended=after,original=first,fixed=current,extra=extras,external=0)

if __name__=='__main__':print(verify())
