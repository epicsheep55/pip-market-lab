"""Model time spent in the original final eligibility callback. Synthetic candidates only."""
from contextlib import ExitStack
from pathlib import Path
import json
import runpy
from types import SimpleNamespace as NS
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
UTIL=runpy.run_path(str(HERE/'clock_checks.py'))
T,N,S=UTIL['T'],UTIL['N'],UTIL['S']

async def race(m,mode):
    h=m['httpx']
    hw=UTIL['Hardware'](mode)
    delivered=[]
    calls=[]
    async def respond(req):
        delivered.append((hw.t[0]-T,hw.t[1]-N,hw.folder.stopped))
        return h.Response(400,stream=h.ByteStream(b'{}'))
    with patch.dict(m['Fence'].open.__globals__,clocks=hw.clocks,us=lambda:hw.t[0]):
        scope=m['Fence'](h.MockTransport(respond),T,T+900_000_000,hw.folder,offline=True)
        scope.begin(1)
        scope.phase='pricing'
        scope.stage=tuple(hw.t)
        token=NS(mint='synthetic',dex_id='pumpswap',quote_mint=m['USDC'])
        unit=NS(amount=.6)
        a=m['Attempt'](None,scope,1,token,unit,None,tuple(hw.t))
        scope.active=a
        a.options={'reference_guard':lambda *_:True,'usdc':1.0}
        def eligible(t):
            calls.append(tuple(t))
            if len(calls)==2:
                if mode=='slow':hw.advance(20*S)
                if mode=='stop':hw.folder.stopped=True
            return True
        a.valid=eligible
        settings=m['route']._order_params(token,m['USDC'],token.mint,600000)
        a.expect=('entry',m['checks'].QUOTE,settings)
        a.pair=m['Pair']('order',600000,T,N)
        req=h.Request('GET',m['checks'].QUOTE,params=settings,
                      headers={'User-Agent':'PipReferenceResearch/1.0','Accept-Encoding':'identity','Accept':'application/json'})
        hw.advance(20*S-1000)
        response=await scope.handle_async_request(req)
        await response.aclose()
        assert len(calls)==2 and len(delivered)==len(scope.requests)==1
        stamped=scope.requests[0]
        return dict(recorded_ns=stamped['ns']-N,mock_start_ns=delivered[0][1],
                    stop_at_mock_start=delivered[0][2],external_requests=0)

def run(m):
    results={key:UTIL['sync'](race(m,key)) for key in ('normal','slow','stop')}
    assert all(v['recorded_ns']==20*S-1000 for v in results.values())
    assert results['slow']['mock_start_ns']==20*S and results['stop']['stop_at_mock_start']
    return results

if __name__=='__main__':print(json.dumps(UTIL['run_child']('pressure'),sort_keys=True))
