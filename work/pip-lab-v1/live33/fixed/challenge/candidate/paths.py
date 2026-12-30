"""Additional public-route admission probes using only the in-process mock."""
from pathlib import Path
from types import SimpleNamespace as Box
from unittest.mock import patch
import asyncio
import json
import runpy

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]/'operator/study'
PROBE = runpy.run_path(str(HERE/'probe.py'))
CANDIDATE = '6ab506d2386fa611c10dbdf27144067b1bca92f2f1d2f778208572325fbf12ee'
NS = 10**9


async def exercise(env):
    from tests.test_migration import MINT, POOL
    demo = Box(mint=MINT,pair=POOL,quote_mint=env['WSOL'],dex_id='pumpswap',source='live')
    Case = PROBE['Case']
    q = Case(env)
    result = {}
    try:
        q.f.new=(demo,)
        q.f.phase='safety'
        rpc = 'https://api.mainnet-beta.solana.com/'
        def body(n,keys):
            return {'jsonrpc':'2.0','id':f'{n:020x}','method':'getMultipleAccounts',
                    'params':[keys,{'encoding':'base64','commitment':'finalized'}]}
        keys = list(env['universe'](demo))
        assert await q.ask(rpc,'POST',json=body(1,[MINT]))==1
        assert await q.ask('https://api.jup.ag/price/v3',params={
            'ids':','.join([env['WSOL'],env['USDC'],MINT])})==1
        assert await q.ask(rpc,'POST',json=body(2,keys))==1
        result['fresh_rpc_id_replay_after_normal_requests'] = await q.ask(rpc,'POST',json=body(3,keys))
    finally:
        await q.close()
    q=Case(env)
    try:
        q.f.phase='observations'
        q.f.ready=(demo,)
        target='https://api.kraken.com/0/public/OHLC?'
        assert await q.ask(target+'pair=XBTUSD&interval=5')==1
        result['permuted_predecessor_replay']=await q.ask(target+'interval=5&pair=XBTUSD')
        result['legitimate_successor']=await q.ask(target+'pair=SOLUSD&interval=5')
    finally:
        await q.close()
    for reason in ('stop','cycle','clock_reversal','within'):
        q = Case(env)
        try:
            q.f.phase='safety'
            q.f.new=(demo,)
            q.f.last=q.clock()
            async def pause(seconds):
                assert 2.1 <= seconds <= 2.2
                q.wait={'stop':3*NS,'cycle':30*NS,'clock_reversal':-1,'within':3*NS}[reason]
                if reason=='stop':
                    q.folder.stop=True
            with patch.object(asyncio,'sleep',pause):
                result['queued_'+reason]=await q.ask('https://api.jup.ag/price/v3',params={
                    'ids':','.join([env['WSOL'],env['USDC'],MINT])})
        finally:
            await q.close()
    assert [result['queued_'+x] for x in ('stop','cycle','clock_reversal','within')]==[0,0,0,1]
    return result


if __name__=='__main__':
    print(json.dumps(asyncio.run(exercise(PROBE['load'](STUDY/'candidate.py',CANDIDATE))),sort_keys=True))
