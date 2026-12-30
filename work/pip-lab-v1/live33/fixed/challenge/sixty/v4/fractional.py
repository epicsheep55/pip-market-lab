"""Exercise sub-microsecond dispatch boundaries on the pinned reader, never the launcher."""
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace as NS
from unittest.mock import patch
from email.utils import formatdate
import runpy
import json

HERE=Path(__file__).resolve().parent
U=runpy.run_path(str(HERE/'actual.py'))
N,T,S=U['N'],U['T'],U['S']
GAP=2_125_000_000

async def exercise(m,delta):
    h=m['httpx']
    hw=U['Hardware']('submicro')
    marks=[T*1000,N]
    calls=[]
    async def pause(seconds):
        hw.wait.append(round(seconds*S))
        marks[:]=[T*1000+GAP+999+delta,N+GAP+1000]
        hw.t=[marks[0]//1000,marks[1]]
    async def backend(req):
        calls.append(tuple(marks))
        return h.Response(200,headers={'Date':formatdate(T//1000000,usegmt=True)},stream=h.ByteStream(b'{}'))
    with patch.dict(m['Fence'].open.__globals__,clocks=hw.clocks,exact_clock=lambda:tuple(marks),
                    us=lambda:hw.t[0],asyncio=NS(Lock=m['asyncio'].Lock,sleep=pause)):
        f=m['Fence'](h.MockTransport(backend),T,T+900_000_000,hw.folder,offline=True)
        f.begin(1)
        f.phase='safety'
        f.new=(NS(mint='MOCK'),)
        f.new_slots={'MOCK':1}
        f.last=(T,N)
        f.last_exact=(T*1000+999,N)
        hw.advance(GAP)
        req=h.Request('GET','https://'+m['JUP']+'/price/v3',params={'ids':','.join([m['WSOL'],m['USDC'],'MOCK'])},
                      headers={'User-Agent':'PipReferenceResearch/1.0','Accept-Encoding':'identity','Accept':'application/json'})
        try:
            r=await f.handle_async_request(req)
        except h.RequestError:
            assert delta==-1 and f.stop and not f.requests and not calls
        else:
            await r.aread()
            await r.aclose()
            assert delta>=0 and len(calls)==len(f.requests)==1
            assert f.requests[0]['send_wall_ns']==calls[0][0]==T*1000+999+GAP+delta
            assert f.requests[0]['send_ns']==calls[0][1]
        assert hw.wait==[16_000_999]
        return dict(gap_ns=GAP+delta,wait_ns=hw.wait[0],mock_calls=len(calls),held=f.stop)

def run(m):
    gaps=[U['sync'](exercise(m,x)) for x in (-1,0,1)]
    # The final mark also spends total elapsed life in the real Wire._advance().
    consumed=[]
    for remaining in (9,10,11):
        w=m['timing'].Wire()
        w._initial=0
        w._at=1
        w.stamp=(T*1000,N)
        w._used=w._start=GAP
        w._life=GAP+remaining
        try:w._advance((T*1000+10,N+9))
        except ValueError:consumed.append(False)
        else:consumed.append(True)
    assert consumed==[False,True,True]
    bound=NS(wall=Fraction(T*1000+999,S),tick=N,budget=Fraction(1))
    assert m['is_valid'](bound,(T,N)) and not m['is_valid'](bound,(T-1,N))
    assert m['is_valid'](bound,(T+999999,N+S))
    assert not m['is_valid'](bound,(T+1000000,N+S))
    assert not m['is_valid'](bound,(T+999999,N+S+1))
    return dict(gaps=gaps,elapsed_10ns_against_9_10_11=consumed,external_requests=0)

if __name__=='__main__':print(json.dumps(U['run_child']('fractional'),sort_keys=True))
