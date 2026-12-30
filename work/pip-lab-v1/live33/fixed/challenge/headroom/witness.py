"""Exercise the actual ranking and overlay with pre-parsed synthetic rows and no network."""
import asyncio
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
import time
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
COVER=HERE.parents[1]/'operator/coverage'
FIRST='b3d88699a11332a717ecf1daac963f1d25af6b5d71a1fc8dd27950543af80181'


class Folder:
    @property
    def parent(self):return self
    def joinpath(self,name):
        assert name=='STOP'
        return self
    def exists(self):return False


async def exercise(m, collision):
    from data.mock import strong
    from tests.test_routes import address
    from data.migration import Pubkey, _pump_pool
    f=m['f']
    now=time.time()
    def price(ordinal,volume,age,quote=f.USDC):
        mint=address(ordinal)
        pool=str(_pump_pool(Pubkey.from_string(mint),Pubkey.from_string(quote))[1])
        return strong(now,source='live',mint=mint,pair=pool,quote_mint=quote,age_minutes=age,
                      volume_5m=volume,volume_1h=volume*5,buys_5m=53,sells_5m=47)
    a,b,c=price(121,12000,60),price(122,9000,33,f.WSOL),price(123,5000,54)
    changed=price(122,9000,33)
    d,e=price(124,7000,47),price(125,3000,78)
    other=price(126,5000,55)
    other=replace(other,dex_id='unsupported',pair=e.pair if collision else other.pair)
    source=[[replace(t,observed_at=now-30) for t in (a,b,c)],[a,changed,d,e,other]]
    async def read(self,tag,fn,*args):
        values=source[self.position-1]
        self.health[tag]='ok' if tag=='profiles' or tag.startswith('quote_') else 'empty'
        if tag=='profiles':
            return [c.mint for c in values]
        if tag.startswith('quote_'):
            return {c.mint:c for c in values}
        return {} if tag in ('trending_pools','new_pools') else []
    def deny(*a,**kw):raise AssertionError('unexpected request')
    start=m['us']()
    scope=m['Reads'](m['httpx'].MockTransport(deny),start-1000,start+60000000,Folder(),offline=True)
    stream=m['Stream']()
    out=[]
    async with m['base']['session'](scope) as client:
        with patch.object(m['discover']._Run,'read',read):
            for i in (1,2):
                if i>1:await asyncio.sleep(.01)
                try:
                    out.append(await stream.step(client,scope,i))
                except ValueError:
                    return {'held':True,'position':i}
    r=out[-1]
    return dict(held=False,invalid=r['health']['invalid'],baseline=r['baseline'],chosen=r['chosen'],
                outsider=stream.coins.get(e.mint),synthetic_attempts=len(scope.counters),
                additional=len(stream.research-stream.old))


def worker(path,pin):
    import httpx
    assert sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)
    assert path.resolve()==path and path.parent==COVER and sha256(path.read_bytes()).hexdigest()==pin
    def never(*a,**kw):raise AssertionError('real transport disabled')
    with patch.object(httpx.HTTPTransport,'__init__',never),patch.object(httpx.AsyncHTTPTransport,'__init__',never):
        m=runpy.run_path(str(path))
        return {label:asyncio.run(exercise(m, collision)) for label,collision in [('clean',False),('duplicate',True)]}


if __name__=='__main__':
    print(json.dumps(worker(COVER/'measure.py',FIRST),sort_keys=True))
