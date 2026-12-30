"""Hold the quote constant while the final synthetic eligibility step consumes time."""
from fractions import Fraction
from pathlib import Path
import json
import runpy
from types import SimpleNamespace as NS
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
UTIL=runpy.run_path(str(HERE/'actual.py'))
T,N,S=UTIL['T'],UTIL['N'],UTIL['S']

async def race(m,mode):
    h=m['httpx']
    hw=UTIL['Hardware'](mode)
    delivered=[]
    calls=[]
    async def respond(req):
        delivered.append((hw.t[0]-T,hw.t[1]-N,hw.folder.stopped))
        return h.Response(400,stream=h.ByteStream(b'{}'))
    # A synthetic Order is otherwise eligible. Keep the real entry, pair and transport checks.
    original=m['REFERENCE'].copy()
    try:
        with patch.dict(m['Fence'].open.__globals__,clocks=hw.clocks,us=lambda:hw.t[0],
                        exact_clock=lambda:(hw.t[0]*1000,hw.t[1])):
            scope=m['Fence'](h.MockTransport(respond),T,T+900_000_000,hw.folder,offline=True)
            scope.begin(1)
            scope.phase='pricing'
            scope.stage=tuple(hw.t)
            scope.last=(T,N)
            scope.last_exact=(T*1000,N)
            scope.rate_slots=scope.enrolled_slots=(1,)
            scope.cuts=[dict(position=1)]
            now=T//1000000
            token=NS(mint='synthetic',dex_id='pumpswap',quote_mint=m['USDC'],observed_at=now,
                     migration_at=now,flow_at=now,sale_at=now,macro_at=now,audit_at=now)
            a=m['Attempt'](None,scope,1,token,NS(amount=.6),None,tuple(hw.t))
            scope.active=a
            a.options={'reference_guard':lambda *_:True,'usdc':1.0}
            a.bound=NS(wall=Fraction(now),tick=N,budget=Fraction(30))
            a.wire=m["timing"].Wire()
            a.wire._life=30*S
            a.wire._initial=0
            a.wire._at=1
            a.wire._used=a.wire._start=0
            a.wire.stamp=(T*1000,N)
            def test(step,t,previous):
                a.wire.stamp=(t[0]*1000,t[1])
                a.wire._used=a.wire._start=max((t[0]-T)*1000,t[1]-N)
                return t
            a.test=test
            def eligible(t):
                calls.append(tuple(t))
                if len(calls)==2:
                    if mode=='slow':hw.advance(20*S)
                    if mode=='wall_deadline':hw.t[0]=T+20_000_000
                    if mode=='tick_deadline':hw.t[1]=N+20*S
                    if mode=='stop':hw.folder.stopped=True
                    if mode=='armed':m['REFERENCE']['armed']=True
                    if mode=='active_changed':scope.active=None
                    if mode=='phase_changed':scope.phase='review'
                    if mode=='cut_changed':scope.cuts=[dict(position=2)]
                    if mode=='bound_expired':a.bound.budget=Fraction(19)
                    if mode=='age_expired':token.observed_at=now-90
                    if mode=='stall_20ms':hw.advance(19*S+20_000_000)
                return True
            a.valid=eligible
            params=m['route']._order_params(token,m['USDC'],token.mint,600000)
            a.expect=('entry',m['checks'].QUOTE,params)
            a.pair=m['Pair']('order',600000,T,N)
            req=h.Request('GET',m['checks'].QUOTE,params=params,
                          headers={'User-Agent':'PipReferenceResearch/1.0','Accept-Encoding':'identity','Accept':'application/json'})
            hw.advance(19*S if mode=='stall_20ms' else 20*S-1000)
            try:
                response=await scope.handle_async_request(req)
            except h.RequestError:
                assert len(calls)==2 and mode!='normal' and not delivered and not scope.requests
                assert scope.stop and scope.rejects=={'scope_or_time':1}
                return dict(stopped=True,mock_reads=0)
            await response.aclose()
            assert len(calls)==2 and len(delivered)==len(scope.requests)==1 and mode=='normal'
            stamped=scope.requests[0]
            assert delivered==[(19_999_999,19_999_999_000,False)]
            return dict(stopped=False,mock_reads=1,send_ns=stamped['send_ns']-N)
    finally:
        m['REFERENCE'].clear()
        m['REFERENCE'].update(original)

def run(m):
    scenarios=('normal','slow','stop','wall_deadline','tick_deadline','armed','active_changed',
               'phase_changed','cut_changed','bound_expired','age_expired','stall_20ms')
    results={key:UTIL['sync'](race(m,key)) for key in scenarios}
    assert m['disarmed']() and sum(r['stopped'] for r in results.values())==11
    return dict(cases=results,external_requests=0)

if __name__=='__main__':print(json.dumps(UTIL['run_child']('pressure'),sort_keys=True))
