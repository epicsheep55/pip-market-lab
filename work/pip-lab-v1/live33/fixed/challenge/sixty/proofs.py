"""Isolated release proof deadlines, including alternating clock stalls. No application imports."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS
import ast
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]/'operator'
BASE='4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897'
DEADLINE='b22cc92cf632ece2311764a8704a9796a09314b7d6961c9fc5b97b4d250c9af1'
M=1_000_000
S=1_000_000_000

def functions():
    release=(ROOT/'study/release.py').read_bytes()
    deadline=(ROOT/'trial02/data/reference_deadline.py').read_bytes()
    assert sha256(release).hexdigest()==BASE and sha256(deadline).hexdigest()==DEADLINE
    d=ast.parse(deadline)
    assert all(n.module in ('dataclasses','fractions') for n in d.body if isinstance(n,ast.ImportFrom))
    assert all([x.name for x in n.names]==['math'] for n in d.body if isinstance(n,ast.Import))
    source=ast.parse(release)
    selected=[n for n in source.body if isinstance(n,ast.FunctionDef)
              and n.name in ('need','elapsed','is_valid','safe_age')]
    assert len(selected)==4
    env={'__name__':'__main__'}
    exec(compile(ast.Module([*d.body,*selected],[]),'<proof clocks>','exec'),env)
    return env

def verify():
    if not __debug__:raise RuntimeError('require assertions')
    v=functions()
    now,tick=1_700_000_000,900*S
    def stamp(age):return NS(wall=now,age=age,date_age=age,tick_ns=tick)
    def token():
        return NS(mint='mint',pair='market',migration_verified=True,migration_at=now,
                  observed_at=now,flow_at=now,sale_at=now,macro_at=now,audit_at=now,
                  quote_full=True,quote_at=now+1,exit_quote_at=now+4)
    def at(wall=0,mono=0):return now*M+wall,tick+mono
    cases={'mint':(12,0,0,0,18),'rate':(0,48,0,0,12),
           'observation':(0,0,77,0,13),'migration':(0,0,0,75,15)}
    for _,(mint_age,price_age,market_age,migration_age,room) in cases.items():
        item=token()
        item.observed_at-=market_age
        item.migration_at-=migration_age
        proof=NS(mint_clock=stamp(mint_age),price_clock=stamp(price_age))
        bound=v['capture_deadline'](item,proof,now=now,tick_ns=tick)
        assert bound.budget==room
        current=v['is_valid']
        # A wall tick is a whole microsecond interval. Check its upper edge.
        assert current(bound,at(room*M-1,room*S))
        assert not current(bound,at(room*M,0))
        assert not current(bound,at(0,room*S+1))
        assert not current(bound,at(0,-1))
        assert not current(bound,at(-2,0))
        review=(now+8,tick+5*S)
        prior=v['deadline_at'](bound,item,now=review[0],tick_ns=review[1])
        assert prior==now+room
        # A subsequent monotonic advance spends the remaining time even if wall time stalls.
        later=v['deadline_at'](bound,item,now=review[0],tick_ns=review[1]+(room-8)*S+1,
                               previous=(*review,prior))
        assert later<review[0]
        item.pair='changed'
        assert v['deadline_at'](bound,item,now=review[0],tick_ns=review[1]) is None
    ages={'flow_at':120,'sale_at':120,'macro_at':600,'audit_at':600,'observed_at':90,'migration_at':90}
    for field,limit in ages.items():
        item=token()
        setattr(item,field,now-limit+1)
        assert v['safe_age'](item,at(),at(M-1,S-1000))
        assert not v['safe_age'](item,at(),at(0,S-999))
        assert not v['safe_age'](item,at(),at(M,0))
    return dict(source=DEADLINE,budgets={k:v[-1] for k,v in cases.items()},clocks_checked=len(ages),
                swap_rejected=True,alternating_stall_rejects=len(cases),external_requests=0)

if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
