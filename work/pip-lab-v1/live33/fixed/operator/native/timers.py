"""Measure the monotonic wake pattern of two waits using a local loop only."""
from pathlib import Path
import json,time,asyncio,sys
from hashlib import sha256
async def track():
    samples=[]
    for n in range(24):
        before=time.monotonic_ns()
        due=before+2_100_000_000
        await asyncio.sleep(max(0., (due-time.monotonic_ns())/1e9))
        a=time.monotonic_ns()
        if a<due:await asyncio.sleep((due-a)/1e9)
        b=time.monotonic_ns()
        extra=None
        if a<b<due:
            await asyncio.sleep(min(.05,(due-b)/1e9+time.get_clock_info('monotonic').resolution))
            extra=time.monotonic_ns()-due
        samples.append(dict(first_ns=a-due,second_ns=b-due,extra_ns=extra))
    early=[s for s in samples if s['second_ns']<0]
    return dict(count=len(samples),samples=samples,clock=time.get_clock_info('monotonic').resolution,
                first_early=sum(x['first_ns']<0 for x in samples),second_early=len(early),
                positive=sum(x['first_ns']<x['second_ns']for x in early),
                recovered=sum(x['extra_ns']!=None and x['extra_ns']>=0 for x in early))
if __name__=='__main__':
    path=Path(__file__).with_name('Timers.json')
    assert not path.exists()
    result=asyncio.run(track())
    with path.open('xb')as fp:fp.write((json.dumps(result,sort_keys=True,indent=2)+'\n').encode())
    print({k:v for k,v in result.items() if k!='samples'},sha256(path.read_bytes()).hexdigest())
