"""Hypothetical clock quantization. Distinguish recorded intervals from elapsed intervals."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import runpy

HERE=Path(__file__).resolve().parent
local=runpy.run_path(str(HERE/'focused.py'))
QUANTUM=15_625_000
SECOND=1_000_000_000

def trace(name):
    q,env=local['harness'](name)
    now=[QUANTUM-1_000]
    def reported():return now[0]//QUANTUM*QUANTUM
    requests=[]
    waits=[]
    def fail(*a,**kw):raise AssertionError('unexpected wait or external action')
    async def pause(delay):
        assert not waits and delay==2.1
        waits.append(round(delay*SECOND))
        now[0]=135*QUANTUM
    async def collect(*a,**kw):
        requests.append((reported(),now[0]))
        return {'outAmount':'500000'}
    q.time=NS(monotonic=lambda:reported()/SECOND,time=lambda:1000+now[0]/SECOND,get_clock_info=fail)
    q.asyncio=NS(sleep=pause)
    q.route_preview.eligible=lambda *_:True
    q.route_preview.measure=lambda *a,**kw:(496250,.1)
    q._route=lambda *_:None
    q._request=collect
    client=Mock(params={},auth=None,headers={})
    client.build_request.return_value.headers={}
    pace=q._Pace()
    token=env['Candidate']('synthetic','SIM',1.,1000.,q.USDC)
    def submit(src,dst,raw,entry=None):
        return local['run_sync'](q._leg(client,pace,token,src,dst,raw,entry=entry,plan=env['Plan'](.5,.1),
                    deadline=20.,reference_guard=lambda *_:True,preview_point='inert',usdc=1.))
    entry=submit(q.USDC,token.mint,500000)
    submit(token.mint,q.USDC,entry[1],entry=(entry[0],entry[2]))
    assert len(requests)==2 and waits==[2_100_000_000]
    gap=lambda i:requests[1][i]-requests[0][i]
    assert gap(0)==2_109_375_000 and gap(1)==2_093_751_000
    return dict(hypothetical_tick_ns=QUANTUM,logical_gap_ns=gap(0),underlying_gap_ns=gap(1),
                guarded_reads=len(requests),requested_wait_ns=waits[0],external_requests=0)

def verify():
    old,new=[trace(name) for name in ('trial03','trial04')]
    assert old==new
    return dict(preexisting=True,illustration=new)

if __name__=='__main__':print(verify())
