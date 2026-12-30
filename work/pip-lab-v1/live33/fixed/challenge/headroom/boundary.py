"""Show the effect of an observation expiring across the two local classification times."""
import asyncio
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import json
import runpy
from types import SimpleNamespace
from unittest.mock import patch
import sys

HERE=Path(__file__).resolve().parent
original=runpy.run_path(str(HERE/'witness.py'))
TARGET=original['COVER']/'headroom.py'
PIN='5df83150d7e18ecb2cfb178b977c2431a9ee294557dc2f5c3859a0e519a2b372'

async def example(m,shift):
    from data.mock import strong
    from tests.test_routes import address
    from data.migration import Pubkey, _pump_pool
    f=m['f']
    now=1_800_000_000
    edge=now-f.MAX_AGE
    def quote(n,volume,age,stamp,asset=f.USDC,buys=53):
        mint=address(n)
        pool=str(_pump_pool(Pubkey.from_string(mint),Pubkey.from_string(asset))[1])
        return strong(stamp,source='live',mint=mint,pair=pool,quote_mint=asset,age_minutes=age,
                      volume_5m=volume,volume_1h=volume*5,buys_5m=buys,sells_5m=100-buys)
    a=quote(121,12000,60,now)
    b=quote(122,9000,33,edge)
    outside=quote(125,3000,78,now,buys=45)
    values=[[replace(a,observed_at=now-30),quote(122,9000,33,edge-1,f.WSOL),quote(123,5000,54,now-30)],
            [a,b,quote(124,7000,47,now),outside]]
    ticks=[now-30]
    rank_time=SimpleNamespace(time=lambda:ticks[0])
    observation=SimpleNamespace(time=lambda:ticks[0]+shift)
    async def read(self,tag,fn,*args):
        rows=values[self.position-1]
        self.health[tag]='ok' if tag=='profiles' or tag.startswith('quote_') else 'empty'
        if tag=='profiles':return [c.mint for c in rows]
        if tag.startswith('quote_'):return {c.mint:c for c in rows}
        return {} if tag in ('new_pools','trending_pools','watch') else []
    def deny(*a,**kw):raise AssertionError('unexpected request')
    start=m['us']()
    scope=m['Reads'](m['httpx'].MockTransport(deny),start-1000,start+60000000,original['Folder'](),offline=True)
    stream=m['Stream']()
    async with m['base']['session'](scope) as client:
        with (patch.object(m['discover']._Run,'read',read),
              patch.object(m['discover'],'time',rank_time),patch.object(f,'time',rank_time),
              patch.dict(m['Stream'].step.__globals__,time=observation)):
            await stream.step(client,scope,1)
            await asyncio.sleep(.01)
            ticks[0]=now
            last=await stream.step(client,scope,2)
    by_id={row['coin']:row['tier'] for row in last['rows']}
    return dict(shift_ms=int(shift*1000),age_limit=f.MAX_AGE,baseline=last['baseline'],chosen=last['chosen'],
                native_tier=f._flow_tier(b,now),recorded_tier=by_id[stream.coins[b.mint]],
                newcomer_tier=by_id[stream.coins[outside.mint]],expired=last['health']['expired'],
                invalid=last['health']['invalid'],dispatches=scope.counters.total())

def worker():
    import httpx
    assert sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    assert sha256(TARGET.read_bytes()).hexdigest()==PIN
    def never(*a,**kw):raise AssertionError('real transport disabled')
    with patch.object(httpx.HTTPTransport,'__init__',never),patch.object(httpx.AsyncHTTPTransport,'__init__',never):
        m=runpy.run_path(str(TARGET))
        return [asyncio.run(example(m,shift)) for shift in (0,.001)]

if __name__=='__main__':print(json.dumps(worker(),sort_keys=True))
