"""Run from an isolated staging copy with the fixed offline runner only."""
import asyncio, hashlib, json, unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from data import public_context as pc, feeds, direct_pools as ray, jupiter_leads as jup
from data.discovery import LaunchQueue
from live.tokens import USDC
from tests.test_actionable_rank import NOW, address
from tests.test_migration import MINT, USDC_POOL
from tests.test_jupiter_leads import candidate
from tests.test_public_context import active, listing, direct

AGE=7*86400
ordinals=[address(i) for i in range(100,161)]
rest=[address(i) for i in range(180,250)]
prior=[address(i) for i in range(301,331)]
ray_pair=address(443)
pool=candidate(quote_mint=USDC,pair=USDC_POOL)

def raw(m,end=1000):
    ms=(NOW-AGE)*1000+end
    return direct(m,createTime=ms-1,migrateTime=ms)

def digest(ids):
    return hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:20]

class Client:pass

class Matrix(unittest.IsolatedAsyncioTestCase):
    async def one(self,k,n,mode):
        self.wall=NOW
        self.tick=100
        rows=[[],[],[],[raw(MINT)]]
        profiles=ordinals[:n]
        pop,primary,overflow=(),(),()
        new={}
        watched={}
        pending={}
        sample=pool
        held=[]
        quiet={}
        if k=='jup':pop=(MINT,)
        if k=='jup30':pop=tuple(rest[:29]+[MINT])
        if k=='jup31':pop=tuple(rest[:30]+[MINT])
        if k=='ray' or k=='tail':
            sample=replace(pool,dex_id='raydium',pair=ray_pair)
            if k=='ray':primary=((MINT,ray_pair),)
            else:overflow=((MINT,ray_pair),)
        if k=='profile':profiles=profiles+[MINT]
        if k=='baseline':rows[0]=[listing(MINT)]
        if k=='held':held=[MINT]
        if k in ('spare','queue_top','queue_extra','queue_main','quiet_launch'):
            num=30 if k.startswith('queue') else 29
            pending={m:(NOW-770+i,0) for i,m in enumerate([MINT]+prior[:num])}
            if k=='queue_top':pop=(prior[-1],)
            if k=='queue_extra':overflow=((prior[-1],ray_pair),)
            if k=='queue_main':primary=((prior[-1],ray_pair),)
        if k.startswith('watch'):
            age=10 if k=='watch_rest' else 40
            w=feeds._WatchedPool((pool.pair,pool.dex_id,pool.quote_mint),NOW-age,NOW-age,NOW-age)
            watched[MINT]=w
            if k=='watch_full':
                watched.update((m,replace(w,checked_at=NOW-39)) for m in prior)
            if k=='watch_bad':sample=replace(pool,pair=ray_pair)
        if k in ('quiet','active','quiet_launch','double','mixed'):
            rows[0]=[listing(m) for m in prior]
            if k!='active':quiet[prior[-1]]=NOW
            if k=='double':quiet[prior[-2]]=NOW
            if k=='mixed':rows[3]+=[direct(m) for m in rest[:6]]
        if k.startswith('mix'):
            rows[3]=[raw(MINT),raw(rest[0]),raw(rest[1])]+[direct(m) for m in rest[2:8]]
            if k=='mix_jup':
                pop=tuple(rest[2:4])
            if k=='mix_bias':
                rows[1]=[active(m) for m in [*prior,*rest[:12]]]
                quiet[prior[-1]]=NOW
        if k=='oversize':
            rows[3]=[raw(MINT),*[direct(address(i)) for i in range(1000,1100)]]
        if k.startswith('flow'):
            rank=int(k[4:])
            rows[1]=[active(m) for m in [*rest[:rank-1],MINT]]
            quiet[rest[29]]=NOW
        if k=='old_raw':rows[3]=[raw(MINT,(AGE-600)*1000+1)]
        a=feeds.MarketFeeds.__new__(feeds.MarketFeeds)
        a.client=Client()
        a._fetch=a._jupiter_ids=a.scan_epoch=a._watch_poll=None
        a.launches=LaunchQueue()
        a.launches.pending=pending
        a._quiet_leads=quiet
        a._watched=watched
        a._resting_reviews={}
        a.reviewed={}
        a.funded_search=a.direct_enabled=True
        a.search_sol_price=60
        pages=[]
        lookup=[]
        async def read(_,i):
            pages.append(i)
            return rows[i],'',0
        async def discover(kind):return profiles if kind=='profiles' else [],'ok'
        async def gecko(kind):return new if kind=='new_pools' else {},'ok'
        async def direct_discover(*args):return ray.Listing(primary,NOW,450,extra=overflow)
        async def jupiter(*args):
            if mode=='discovery':
                await asyncio.sleep(0)
                self.wall,self.tick=NOW+1.001,101.001
            return jup.Listing(pop,NOW,450)
        async def collect(ids):
            self.assertTrue(0<len(ids)<=30)
            lookup.append(tuple(ids))
            if mode=='cross':
                self.wall,self.tick=NOW+1.001,101.001
            return ({MINT:replace(sample,observed_at=self.wall)} if MINT in ids else {}),'ok'
        a._discover,a._gecko,a._quotes=discover,gecko,collect
        a._direct=SimpleNamespace(discover=direct_discover)
        a._popular=SimpleNamespace(discover=jupiter)
        with patch.object(pc,'_panel',read):
            ctx=await pc.market_context(a.client)
            age={'fresh':.5,'boundary':1,'expired':1.001,'refresh':180,'cross':.5,'discovery':.5}[mode]
            self.wall,self.tick=NOW+age,100+age
            found,_=await a._market(held)
        ids=[m for g in lookup for m in g]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(pages,[0,1,2,3]+([0,1,2] if mode=='refresh' else []))
        cache=pc._cache[a.client]
        self.assertTrue(len(cache.usdc_ids)<=100)
        self.assertTrue(len(a._watched)<=90)
        if k=='oversize':self.assertEqual(len(cache.usdc_ids),100)
        if k=='old_raw':self.assertFalse(cache.usdc_ids)
        if k=='held':self.assertNotIn(MINT,ids)
        watch=a._watched.get(MINT)
        return {'lookups':[[len(g),len(set(g)),digest(g)] for g in lookup],
                'total':len(ids),'distinct':len(set(ids)),'quoted':MINT in ids,
                'raw':len(cache.usdc_ids),'panels':len(pages),'admitted':MINT in found,
                'watch':None if watch is None else [watch.listed_at-NOW,watch.latest_at-NOW,watch.checked_at-NOW],
                'rest':MINT in a._resting_reviews,'pending':sum(bool(t) for _,t in a.launches.pending.values()),
                'quiet':len(a._quiet_leads),'tail':sum(m in ids for m in rest[2:5]),
                'ordinary_tail':prior[-1] in ids,'leads':len(a.context.leads)}

    async def test_same_scanner_state(self):
        asyncio.get_running_loop().set_debug(False)
        clock=SimpleNamespace(time=lambda:self.wall,monotonic=lambda:self.tick)
        for src in (feeds,pc,jup,ray):
            self.enterContext(patch.object(src,'time',clock))
        self.enterContext(patch.object(feeds,'record_volume',lambda *v:None))
        categories=('alone jup jup30 jup31 ray tail profile baseline held spare queue_top queue_extra '
                    'queue_main quiet_launch watch_due watch_rest watch_full watch_bad quiet active double '
                    'mixed mix mix_jup mix_bias oversize flow31 flow59 flow60 flow61 old_raw').split()
        data={}
        for k in categories:
            for n in (0,1,27,28,29,30,31,59):
                for mode in ('fresh','boundary','expired','refresh','cross','discovery'):
                    data[f'{k}/{n}/{mode}']=await self.one(k,n,mode)
        raw=(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n').encode()
        target=Path(__file__).resolve().parents[2]/'Frames.json'
        if not target.exists():
            with target.open('xb') as f:f.write(raw)
        self.assertEqual(hashlib.sha256(target.read_bytes()).digest(),hashlib.sha256(raw).digest())
