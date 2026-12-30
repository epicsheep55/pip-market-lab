"""Three original slots, independent envelope challenge, no price route."""
import asyncio
from collections import Counter
from email.utils import formatdate
import json
from pathlib import Path
import runpy
import time

HERE=Path(__file__).resolve().parent
prepared=runpy.run_path(str(HERE/'candidate_check.py'))
base=prepared['baseline']
current=prepared['module']
initial=runpy.run_path(str(base.PROTO),run_name='baseline_admission_only')
httpx=base.httpx
gate=runpy.run_path(str(HERE/'critic/challenge.py'))['check']
addresses=runpy.run_path(str(HERE.parent/'screen/stop_gap/fixtures.py'))['candidates']


async def mixed(timeout=False):
    # Reuse A/B/C from the safety test. B's risk score is over the ready cutoff.
    # C has no mint. Only A can reach the migration and subsequent tape checks.
    now=time.time()
    a,b,c=tokens=addresses(now)
    reports=base.Reports(batch=True)
    feed=base.Feed(a,now)
    body_reads=Counter()
    kinds=Counter()
    seen=[]
    def respond(req):
        kind=current['fields'](req,f)
        kinds[kind]+=1
        if kind in ('listing','dex_quotes'):
            path=req.url.path
            if 'profiles' in path:
                content=[dict(chainId='solana',tokenAddress=t.mint) for t in tokens]
            elif 'boosts' in path:
                content=[]
            else:
                assert path=='/tokens/v1/solana/'+','.join(t.mint for t in tokens)
                content=[dict(chainId='solana',pairAddress=t.pair,dexId=t.dex_id,
                    baseToken=dict(address=t.mint,symbol='SYN'),quoteToken=dict(address=t.quote_mint),
                    priceUsd='1',pairCreatedAt=int((now-1200-i*60)*1000),priceChange=dict(m5=2.,h1=3.),
                    volume=dict(m5=3000.-100*i,h1=12000.),txns=dict(m5=dict(buys=28,sells=12)),
                    liquidity=dict(usd=45000.-1000*i)) for i,t in enumerate(tokens)]
            response=httpx.Response(200,json=content,headers={'date':formatdate(now,usegmt=True),'age':'0'})
        elif kind in ('sales','macro','gecko_lists'):
            response=feed(req)
        else:
            assert kind in ('mint','rug','price','migration')
            if timeout and kind=='rug' and req.url.path.endswith('/'+b.mint+'/report'):
                raise httpx.ConnectTimeout('synthetic')
            response=reports(req)
        raw=response.read()
        return httpx.Response(200,stream=base.Split(raw,kind,body_reads),headers=response.headers)

    start=current['us']()
    f=current['Fence'](httpx.MockTransport(respond),start,start+60_000_000,HERE,offline=True)
    warnings={}
    async with current['session'](f) as client:
        f.begin(1)
        t=f.base[1]/1e9
        chosen,health=await prepared['selected'](client,1,{})
        assert health['state']=='selected' and health['slots']=='1,2,3'
        assert [x.mint for x in chosen]==[x.mint for x in tokens]
        f.phase='safety'
        f.new=tuple(chosen)
        rows=await current['safety'].screen(client,list(chosen),cycle_started=t,position=1,warnings=warnings)
        assert [r.index for r in rows]==[0,1,2]
        results=[r.reason for r in rows]
        assert results==['ready','report_missing' if timeout else 'safety_refused','mint_unverified'],results
        assert [r.proof is not None for r in rows]==[True,False,False]
        assert f.mid==(a.mint,c.mint) and reports.groups=={'mint':['A','C'],'price':['A','C']}
        f.phase='observations'
        f.ready=(rows[0].candidate,)
        item,=await current['observe'].observe(client,f.ready,cycle_started=t)
        out=current['safety'].retain_tape(rows[0],item,warnings=warnings)
        assert out.reason=='ready' and current['market'](out.candidate,time.time())
        assert not f.sends and kinds==f.counters and f.open()
        assert kinds==Counter(listing=2,gecko_lists=1,dex_quotes=1,rug=3,mint=1,price=1,
                              migration=1,macro=2,sales=1)
        assert body_reads==kinds-Counter(rug=int(timeout))
        if timeout:
            assert f.problems==Counter(rug_timeout=1)
            assert f.rejects==Counter(scope_or_time=1),f.rejects
        else:
            assert not f.problems and not f.rejects
    return dict(slot_results=results,mint_and_price_slots=[1,3],observed_slots=[1],
                reports_sent=kinds['rug'],total_mock_calls=kinds.total(),
                guard_holds=dict(f.rejects),transport_failures=dict(f.problems))


async def check():
    identity,_=base.build(time.time(),time.monotonic_ns())
    return dict(batch=await mixed(),timeout=await mixed(True),
                initial_envelope=await gate(initial,identity),
                candidate_envelope=await gate(current,identity))


if __name__=='__main__':
    with asyncio.Runner(loop_factory=base.LocalLoop) as runner:
        print(json.dumps(runner.run(check()),sort_keys=True))
