"""Inspect the synthetic preflight repeatedly. No public data or attempts to enter an order."""
from pathlib import Path
import sys,asyncio,tempfile,runpy,time,collections,json,linecache
from unittest.mock import patch
here=Path(__file__).resolve().parent
ctl=runpy.run_path(str(here/'first-controls.txt'))
v=ctl['x']
queue=collections.Counter()
fail=collections.Counter()
async def review(tmp,pre,backend,*,synthetic):
    f=v['Fence'](backend,pre['start_us'],pre['until_us'],tmp,offline=True)
    async with v['session'](f) as c:
        study=v['Study'](f,c)
        state={}
        prior=v['Attempt'].prepare
        def trace(frame,event,arg):
            if event=='exception':
                f=Path(frame.f_code.co_filename)
                if f.name in ('scanner.py','guard.py','adapter.py','reference_rate.py','reference_deadline.py','select_preview.py'):
                    state.setdefault('errors',[]).append((f.name,frame.f_lineno,arg[0].__name__))
            return trace
        def inspect(item):
            sys.settrace(trace)
            try:
                val=prior(item)
                state.update(prep=val,stage_ticks=(item.phase[1]-item.anchor[1])//1000000)
                if not val and item.wire:
                    state.update(wire=item.wire.ready)
                    if state.get('errors'):
                        fail[tuple(state['errors'])]+=1
                        for a,b in [(item.proof.mint_clock,item.proof.price_clock)]:
                            state['clocks_ns']=[(str(h.wall),h.tick_ns) for h in (a,b)]
                        state['anchor']=item.anchor
                        state['stage']=item.phase
                return val
            finally:sys.settrace(None)
        async def suppress(a):return None
        with patch.object(v['Attempt'],'prepare',inspect),patch.object(v['Attempt'],'run',suppress):
            r=await study.collect(1)
        why=study.diagnostics[0]['reason']
        queue[(why,state.get('stage_ticks'))]+=1
        if why!='assigned' and sum(fail.values())<=2:print(why,state)
        assert not f.requests or all(x['kind']=='price' for x in f.requests)
        raise InterruptedError
async def main(n):
    ctl['test'].__globals__['runner']['collect']=lambda x,tmp,pre,b,synthetic:review(tmp,pre,b,synthetic=synthetic)
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(n):
            try:
                await ctl['test'](Path(tmp)/str(i),'reverse')
            except InterruptedError:pass
    print(queue,fail)
if __name__=='__main__':asyncio.run(main(int(sys.argv[1])))
