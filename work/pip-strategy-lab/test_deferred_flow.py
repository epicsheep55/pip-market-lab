"""Exercise integration with fake quotes only. All public client methods patched before use."""
import json,io,unittest,asyncio
from copy import deepcopy
from unittest.mock import patch,AsyncMock
from types import SimpleNamespace
from collections import Counter
from contextlib import redirect_stdout
import time
from test_followup import example
from deferred_lab import OPEN,FOCUS,filters,terms,entry_signal
from deferred_stream import Check
from deferred_report import secondary
from strategy import START,PRIMARY,market_key
from archives import Archive
from test_observation import simulated_pair

class Integration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        r,c,s,a,p,t,packet=example()
        shift=int((OPEN+4200-r["at"])//300)*300
        prior=deepcopy(t.rows[r["mint"]])
        for x in prior:
            for k,v in x.items():
                if (k.endswith("_at")or k=="at")and isinstance(v,(float,int)):x[k]+=shift
        r=prior[-1]
        for b in packet["bars"]:b[0]+=shift
        packet['fetched_at']+=shift
        import dataclasses
        c=dataclasses.replace(c,**{k:v for k,v in r.items()if k.endswith("_at")and k in c.__dataclass_fields__})
        s["at"]=r["at"]
        a['as_of']+=shift
        p=simulated_pair(r,terms(r,60.).principal_raw)
        t.rows[r["mint"]]=prior
        t.last_cycle=r['cycle']
        t.seeded=True
        self.s=dict(portfolio=a,at=r['at'],cycle=r['cycle'],scans=[s],phase='watching',sources={})
        self.cur=dict(rows=[r],saved=r["at"]+4,cycle=r["cycle"],at=r["at"],picked=None,healthy=True,
                      rates=dict(at=a['as_of'],usdc=a['usdc_price'],sol=a['sol_price']))
        self.r=r
        self.s0=s
        self.c=c
        self.p=p
        self.a=a
        self.hist=prior
        self.b=packet
        self.t=t
        self.clock=[r['at']+4.1]
    async def exercise(self,*,skip=False,unavailable=False):
        c=Check()
        c.tail=self.t
        c.log=io.StringIO()
        c.logit('opened',start=OPEN,cutoff=__import__("deferred_lab").CLOSE)
        async def pair(*args,**kw):
            self.clock[0]=self.r['at']+11
            return self.p
        async def sale(row,amount,*,due):
            self.clock[0]=due+2
            if unavailable:return dict(status="unsupported")
            return dict(raw=amount,minimum=850000,status="ok",sent=due+1,received=due+2,impact=.3)
        async def mark(row,result):
            self.clock[0]=result["received"]+1
            return dict(mint=row['mint'],pair=row['pair'],quote=row["quote_mint"],venue=row["dex_id"],
                    sent=result['received']+.1,received=self.clock[0],price=str(.86e6/result['raw']))
        with patch.object(time,"time",side_effect=lambda:self.clock[0]),\
            patch.object(self.t,"available",return_value=not skip),patch.object(self.t,'bar_ok',return_value=True),\
            patch("deferred_stream.verify_rent",return_value=True),patch("deferred_stream.load",return_value=self.s),\
            patch("deferred_stream.source_matches",return_value={self.r["mint"]:(self.s0,self.c)}),\
            patch("deferred_stream.request_bars",return_value=("ok",self.b)),\
            patch.object(c.quote,"pair",side_effect=pair),patch.object(c.quote,"leg",side_effect=sale),\
            patch.object(c.spot,"get",side_effect=mark),patch.object(c.quote,"meta",side_effect=AssertionError("unexpected lookup")),\
            redirect_stdout(io.StringIO()):
            await c.observe(self.cur)
            if not skip:
                self.assertEqual(len(c.waiting),2)
                while c.waiting:
                    self.clock[0]=c.waiting[0][0]+1
                    v=deepcopy(self.a)
                    v['as_of']=self.clock[0]-9
                    self.s['portfolio']=v
                    await c.mature()
        events=[json.loads(l)for l in c.log.getvalue().splitlines()]
        events[0]["saved"]=OPEN-270
        self.stream=events
        self.obs=SimpleNamespace(rows={(r['cycle'],r['mint']):r for r in self.hist},scans={self.r["cycle"]:self.cur})
        self.archive=Archive()
        start=int(self.r['at']//60)*60
        data={s:dict(l=self.r["price"]*.995,h=self.r["price"]*1.2,c=self.r["price"],v=12)for s in range(start,start+65*60,60)}
        self.archive.by={market_key(self.r):[(start+75*60,data)]}
        return secondary(self.obs,stream=self.stream,archive=self.archive,now=start+80*60)
    async def test_all(self):
        q=await self.exercise()
        self.assertEqual(q["qualified"],1)
        for h in ("15","60"):
            v=q['results'][h][PRIMARY]
            self.assertEqual(v["entered"],1)
            self.assertEqual(v["unresolved"],0)
            self.assertGreater(v['outcomes']['net'],0)
            self.assertFalse(v["outcomes"]["lead"])
        last=deepcopy(self.stream)
        next(x for x in last if x["kind"]=="receipt")["repeat"]["risk"]=False
        with self.assertRaises(ValueError):secondary(self.obs,stream=last,archive=self.archive)
    async def test_missing(self):
        q=await self.exercise(unavailable=True)
        self.assertEqual(q["results"]["15"][PRIMARY]["unresolved"],1)
    async def test_priority(self):
        q=await self.exercise(skip=True)
        self.assertFalse(q["qualified"])
        self.assertEqual(q["skips"],{"primary or provider busy":1})
if __name__=="__main__":unittest.main()
