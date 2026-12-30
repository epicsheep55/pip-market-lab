"""Two synthetic discovery pages, native parsing, distinct batch dates and no HTTP work."""
from pathlib import Path
import asyncio
from types import SimpleNamespace
from unittest.mock import patch
import json
import runpy
from hashlib import sha256
import sys

HERE=Path(__file__).resolve().parent
B=runpy.run_path(str(HERE/'boundary.py'))

async def exercise(m,ms):
    from tests.test_routes import address
    from data.migration import Pubkey, _pump_pool
    f=m['f']
    now=1800000000
    edge=now-f.MAX_AGE
    def raw(n,qty,age,asset=f.USDC,buys=53):
        mint=address(n)
        pair=str(_pump_pool(Pubkey.from_string(mint),Pubkey.from_string(asset))[1])
        return dict(chainId='solana',pairAddress=pair,priceUsd='1',liquidity={'usd':120000},
                    baseToken={'address':mint},quoteToken={'address':asset},
                    dexId='pumpswap' if qty else 'unsupported',pairCreatedAt=(now-age*60)*1000,
                    txns={'m5':{'buys':buys,'sells':100-buys}},volume={'m5':qty,'h1':5*qty},
                    priceChange={'m5':5.5,'h1':12})
    a=raw(121,12000,60)
    b=raw(122,9000,33)
    first=[a,raw(122,9000,33,f.WSOL),raw(123,5000,54)]
    older=[b,raw(123,0,54)]+[raw(i,0,50) for i in range(140,168)]
    latest=[a,raw(124,7000,47),raw(125,3000,78,buys=45)]
    assert len(older)==30
    ids=lambda entries:[e['baseToken']['address'] for e in entries]
    groups=[]
    async def fetch(self,url,*args,**kwargs):
        tag=m['discover']._TAG.get()
        rows,stamp=(first,edge-1) if self.position==1 else (older,edge)
        if tag in ('profiles','boosts'):
            source=rows if tag=='profiles' else (latest if self.position==2 else [])
            data=[dict(chainId='solana',tokenAddress=k) for k in ids(source)]
        elif tag in ('trending_pools','new_pools'):
            data={'data':[]}
        elif tag.startswith('quote_'):
            data,stamp=(latest,now) if tag=='quote_2' else (rows,stamp)
            assert url.endswith('/'+','.join(ids(data)))
            groups.append(len(data))
        else:raise AssertionError(tag)
        self.health[tag]='empty' if tag in ('trending_pools','new_pools') or not data else 'ok'
        return data,stamp,'OK'
    def deny(*a,**kw):raise AssertionError('unexpected request')
    start=m['us']()
    scope=m['Reads'](m['httpx'].MockTransport(deny),start-1000,start+60000000,B['original']['Folder'](),offline=True)
    stream=m['Stream']()
    ticks=[now-30]
    clock=SimpleNamespace(time=lambda:ticks[0])
    async with m['base']['session'](scope) as client:
        with (patch.object(m['discover']._Run,'_fetch',fetch),
              patch.object(m['discover'],'time',clock),
              patch.object(f,'time',clock),
              patch.dict(m['Stream'].step.__globals__,time=SimpleNamespace(time=lambda:ticks[0]+ms/1000))):
            await stream.step(client,scope,1)
            await asyncio.sleep(.01)
            ticks[0]=now
            last=await stream.step(client,scope,2)
    tiers={r['coin']:r['tier'] for r in last['rows']}
    return dict(shift_ms=ms,group_sizes=groups,baseline=last['baseline'],chosen=last['chosen'],
                native_tier=f._flow_tier(f._quote(b,edge),now),stored_tier=tiers[stream.coins[address(122)]],
                fresh_tier=tiers[stream.coins[address(125)]],expired=last['health']['expired'],
                invalid=last['health']['invalid'],dispatches=scope.counters.total())

def worker():
    import httpx
    assert sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    assert sha256(B['TARGET'].read_bytes()).hexdigest()==B['PIN']
    def never(*a,**kw):raise AssertionError('real transport disabled')
    with patch.object(httpx.HTTPTransport,'__init__',never),patch.object(httpx.AsyncHTTPTransport,'__init__',never):
        m=runpy.run_path(str(B['TARGET']))
        return [asyncio.run(exercise(m,ms)) for ms in (0,1)]

if __name__=='__main__':print(json.dumps(worker(),sort_keys=True))
