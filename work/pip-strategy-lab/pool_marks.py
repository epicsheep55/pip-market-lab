"""Independent pool marks for sale band checks. No credentials, send or trading calls."""
from __future__ import annotations
import asyncio
import time
import httpx
from decimal import Decimal as D
from records import finite, public_market
from quote_only import from_review, safe

BASE="https://api.dexscreener.com/latest/dex/pairs/solana/"
def extract(data,r,started,received):
    if not isinstance(data,dict)or not finite(started)or not finite(received)or not 0<=received-started<=4:
        return None
    items=data.get("pairs")
    if not isinstance(items,list)or len(items)!=1 or not isinstance(items[0],dict):return None
    d=items[0]
    if d.get('chainId')!='solana'or d.get('pairAddress')!=r['pair']or d.get('dexId')!=r["dex_id"]:return None
    if any(not isinstance(d.get(t),dict)or d[t].get('address')!=r[f]for t,f in [
            ('baseToken','mint'),('quoteToken','quote_mint')]):return None
    raw=d.get("priceUsd")
    if type(raw)is not str or not 0<len(raw)<=42:return None
    try:
        mark=D(raw)
        if not mark.is_finite() or not D("1e-18")<=mark<=D("1e10"):return None
    except ArithmeticError:return None
    return dict(price=raw,sent=started,received=received,mint=r['mint'],pair=r['pair'],
                quote=r['quote_mint'],venue=r['dex_id'])

class Marks:
    def __init__(self):
        self.n=0
        self.next=0
        self.limit=170
    async def get(self,r,leg):
        if (leg.get("status")!="ok" or not finite(leg.get("received"))or self.n>=self.limit
             or time.monotonic()<self.next or not 0<=time.time()-leg["received"]<=4
             or not public_market(from_review(r)) or not safe(None,8)):
            return None
        try:
            async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=2.5) as c:
                if not safe(None,7):return None
                self.n+=1
                self.next=time.monotonic()+6
                started=time.time()
                async with asyncio.timeout(3.1):
                    x=await c.get(BASE+r["pair"])
                if x.status_code==429:self.next=time.monotonic()+1800
                if x.status_code in (401,403,418,451):self.limit=0
                if x.status_code!=200 or len(x.content)>300000:return None
                return extract(x.json(),r,started,time.time())
        except (httpx.HTTPError,ValueError,TimeoutError,KeyError,TypeError,OSError,ArithmeticError):
            return None
