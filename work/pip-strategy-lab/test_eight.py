"""Offline fixtures for the literal $8 procurement, admission and replay."""
from __future__ import annotations
import io,unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch,AsyncMock
from eight_read import *
from test_smaller import example
from test_observation import simulated_pair
from data.entry_quotes import _Pace,_leg

def shift(x,delta):
    if isinstance(x,dict):return {k:shift(v,delta)for k,v in x.items()}
    if isinstance(x,list):return [shift(q,delta)for q in x]
    if type(x)is float and 1.79e9<x<1.8e9:return x+delta
    if type(x)is int and 1.79e9<x<1.8e9:return x+int(delta)
    return x

class EightChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        r,c,s,h,pk,rt,_=example()
        self.r,self.c,self.snap,self.rate=r,c,s,rt
        self.m=r["mint"]
        self.hist=[marked(dict(r,at=r["at"]-i,observed_at=r["observed_at"]-i,audit_at=r["audit_at"]-i,
           price=r["price"]*(1-i/30000)))for i in (660,330)]
        self.by=r["at"]+11
        self.req,_,_,self.book,self.price,self.setup,_=request_plan(60,rt,r,c,self.by)
        self.pair=simulated_pair(r,self.price.principal_raw)
        self.paper,self.proof,self.policies=await recompute(60,r,c,s,self.hist,set(),rt,self.pair,6,self.by)
    def test_dollar_floor(self):
        for sol in (54.,59.1324,61.71234,65.9926,68.):
            b=base(sol,sol)
            self.assertLessEqual(b.cash_equity_usd,D(8))
            self.assertGreater(b.cash_equity_usd,D("7.999999"))
            x=request_plan(sol,dict(self.rate,sol=sol),self.r,self.c,self.by)
            self.assertLessEqual(x[4].basis_usd+x[5],min(CAP,b.cash_equity_usd/10))
            self.assertGreaterEqual(x[4].principal_raw,420000)
    def test_exact_budget_and_setup(self):
        self.assertEqual(self.price.principal_raw,700863)
        self.assertEqual(self.setup,D(".0482685"))
        self.assertTrue(all(x["accepted"]for x in self.policies.values()))
        self.assertAlmostEqual(self.policies["shared"]["threshold"]-self.policies["original"]["threshold"],.003)
        self.assertEqual(self.policies["original"]["principal"],self.policies["shared"]["principal"])
    def test_stop_is_different(self):
        b=base(60,61.4)
        status=costs(b,self.req,690000,self.by)
        self.assertEqual(status["original"],dict(accepted=False,why="stop margin"))
        self.assertTrue(status["shared"]["accepted"])
        self.assertFalse(costs(b,self.req,800000,self.by)["shared"]["accepted"])
    def test_cap_and_timing(self):
        for rt,r in ((self.rate,dict(self.r,reference_amount=.6)),(dict(self.rate,sol=9000),self.r),
                     (dict(self.rate,at=self.by+1),self.r)):
            with self.assertRaises(ValueError):request_plan(60,rt,r,self.c,self.by)
        for raw in (419999,800001,None,True,.42):
            with self.assertRaises(ValueError):assess(self.book,self.req,raw,self.by,"shared")
        q=pair_quote(self.pair,self.r,6)
        with self.assertRaises(ValueError):
            assess(self.book,self.req,self.price.principal_raw-1,self.by,"shared",q)
    def test_full_ballot(self):
        self.assertEqual(self.proof["rules"]["pip"]["count"],7)
        self.assertEqual(self.proof["rules"][MAIN]["count"],10)
        self.assertEqual(len(self.paper["yes"]),7)
        self.assertEqual(set(self.paper["yes"]),GATES)
        self.assertTrue(self.proof["rules"][MAIN]["admission"])
        self.assertFalse(self.r["route_valid"])
        scr,names=screening(self.r,self.c,self.snap,self.hist,set(),self.by)
        self.assertEqual(scr,"eligible")
        self.assertEqual(names,["strength_pool","strength_repeat"])
    def test_vetoes_and_admission(self):
        for k in GATES:
            y=sorted((GATES|FLOWS)-{k})
            r=dict(self.paper,yes=y)
            z=score(r,self.hist,self.by,set())
            self.assertEqual(z["rules"][MAIN]["count"],11)
            self.assertFalse(z["rules"][MAIN]["admission"])
            if k in VETOES:self.assertFalse(z["rules"][MAIN]["quorum"])
        z=score(self.paper,self.hist,self.by,{self.m})
        self.assertTrue(z["adverse"])
        self.assertFalse(any(x["admission"]for x in z["rules"].values()))
        self.assertEqual(ceiling(self.paper,z),[])
    def test_replay_no_lookahead(self):
        base0=score(self.r,self.hist,self.by,set())
        future=marked(dict(self.r,at=self.by+5,observed_at=self.by+4,price=500,top10_pct=99))
        self.assertEqual(base0,score(self.r,[*self.hist,future],self.by,set()))
        self.assertFalse(ceiling(self.r,score(self.r,[],self.by,set())))
    async def test_no_upgrades_on_stale_or_missing_data(self):
        for pair,delta,warnings in ((self.pair,30,set()),(self.pair,0,{self.m}),
            (dict(self.pair,buy=dict(self.pair["buy"],impact=1.001)),0,set()),
            (dict(self.pair,reverse=dict(self.pair["reverse"],raw=14)),0,set()),
            (dict(self.pair,buy=dict(self.pair["buy"],raw=691001)),0,set())):
            q=await recompute(60,self.r,self.c,self.snap,self.hist,warnings,self.rate,pair,6,self.by+delta)
            self.assertIsNone(q)
    async def test_one_hint_only(self):
        c=replace(self.c,dex_id="pumpswap",quote_mint=WSOL)
        pace=_Pace(next_alternate=float("inf"))
        for buy,hint0 in ((True,"clmm"),(False,"v4")):
            a,b=(USDC,c.mint)if buy else(c.mint,USDC)
            with patch("eight_stream._leg",new_callable=AsyncMock)as quote:
                await alternative(None,pace,c,a,b,633333,narrow_bridge=True)
                self.assertEqual(quote.await_count,1)
                self.assertEqual(quote.await_args.kwargs["alternate"],hint0)
        self.assertEqual(hint(dict(self.r,quote_mint=USDC),True),"")
        with self.assertRaises(Unavailable):
            await alternative(None,pace,c,WSOL,c.mint,600000,narrow_bridge=True)
        with self.assertRaises(Unavailable):
            await alternative(None,_Pace(),c,USDC,c.mint,600000,narrow_bridge=True)
        self.assertIs(Samples.leg.__globals__["_leg"],_leg)
        self.assertIs(EightPrices.leg.__globals__["_leg"],alternative)
    async def test_guarded_calls(self):
        service=EightPrices(SimpleNamespace(clear=lambda cy:False))
        with patch("eight_stream.time.time",return_value=OPEN+1):
            with self.assertRaises(Unavailable):await service.before(12)
        self.assertEqual(service.n,0)
        self.assertEqual(service.quota,176)
    def test_provider_priority(self):
        u=Upstream(SMALL)
        t=OPEN+500
        u.ready=True
        u.current=dict(cycle=16,saved=t,picked=None)
        self.assertTrue(u.free(16,t))
        self.assertFalse(u.free(17,t))
        u.current["picked"]=self.m
        self.assertFalse(u.free(16,t))
        u.current["picked"]=None
        u.due[16]=t+12
        self.assertFalse(u.free(16,t))
        u.due.clear()
        u.ingest(dict(kind="skip",saved=t,status="buy limited"))
        self.assertGreaterEqual(u.next,t+1800)
        self.assertFalse(u.free(16,t+1))
        u.ingest(dict(kind="complete",saved=CLOSE+60,status="finished",pending=0))
        self.assertFalse(u.free(23,CLOSE+61))
        self.assertTrue(u.free(23,CLOSE+91))
    def test_sale_priority_and_queue(self):
        e=Eight()
        e.record_due(dict(row=self.paper,pair=self.pair,cycle=self.r["cycle"]))
        self.assertEqual([q[4]for q in e.transactions],[15,60])
        self.assertEqual(e.transactions[0][3],self.pair["buy"]["minimum"])
    async def test_visit_timed_observation(self):
        e=Eight()
        e.log=io.StringIO()
        r,c,m=self.r,self.c,self.m
        state=dict(at=r["at"],cycle=r["cycle"],scans=[self.snap])
        e.primary.current=dict(picked=None)
        e.small.current=dict(picked=None,screen={m:"asset pacing"},rows=[dict(r,problem="impact")])
        e.small.history[m]=self.hist
        e.small.sampled[m]=r["at"]-315
        e.samples.usd=AsyncMock(return_value=self.rate)
        e.samples.pair=AsyncMock(return_value=self.pair)
        with patch("eight_stream.OPEN",r["at"]-5),patch("eight_stream.time.time",return_value=self.by),\
              patch("eight_stream.verify_rent",return_value=True),patch("eight_stream.off",return_value=True),\
              patch.object(e,"clear",return_value=True):
            await e.visit(state,[(r,c)])
        self.assertEqual(e.count["sample"],1)
        self.assertEqual(e.count["ticket"],1)
        self.assertEqual(len(e.transactions),2)
        record=json.loads(e.log.getvalue().splitlines()[-1])
        self.assertEqual(record["selected"],[MAIN,"strength_repeat"])
        self.assertEqual(record["principal"],700863)
        self.assertEqual(e.samples.pair.await_count,1)
        self.assertIsNone(e.inflight)
    async def test_priority_blocks_earlier_market(self):
        for kind in ("chosen","recent","stale","flagged"):
            e=Eight()
            e.log=io.StringIO()
            r,c,m=self.r,self.c,self.m
            state=dict(at=r["at"],cycle=r["cycle"],scans=[self.snap])
            e.primary.current=dict(picked=m if kind=="chosen"else None)
            e.small.current=dict(picked=None,screen={m:"asset pacing"},rows=[dict(r,problem="impact")])
            e.small.history[m]=self.hist
            e.small.sampled[m]=r["at"]-(30 if kind=="recent"else 1800 if kind=="stale"else 315)
            if kind=="flagged":e.flagged.add(m)
            e.samples.usd=AsyncMock()
            with patch("eight_stream.OPEN",r["at"]-5),patch("eight_stream.time.time",return_value=self.by):
                await e.visit(state,[(r,c)])
            self.assertFalse(e.count["sample"])
            e.samples.usd.assert_not_awaited()
    async def test_end_cutoff(self):
        e=Eight()
        e.log=io.StringIO()
        e.record_due(dict(row=self.paper,pair=self.pair,cycle=self.r["cycle"]))
        e.samples.usd=AsyncMock()
        with patch("eight_stream.time.time",return_value=CLOSE+3642):
            await e.due()
            await e.due()
        e.samples.usd.assert_not_awaited()
        self.assertEqual(len(e.transactions),0)
        self.assertEqual(e.count["resale"],2)
    def data(self):
        r=self.r
        m=self.m
        cy=r["cycle"]
        delta=int(OPEN+800-r["at"])
        ts=r["at"]+delta
        a=Receipts(False)
        a.feed(dict(kind="start",saved=OPEN-300,protocol="test",start=OPEN,end=CLOSE))
        self.assertIn((m,r["token_program"]),a.known)
        for lane in a.lanes:
            lane.current=dict(picked=None,rows=[shift(dict(r,problem="impact"),delta)],screen={m:"asset pacing"})
            lane.sampled[m]=ts-250
            lane.history[m]=shift(self.hist,delta)
        def rec(kind,secs,**kw):return dict(kind=kind,cycle=cy,saved=ts+secs,**kw)
        a.feed(rec("cycle",4.5,picked=m,at=ts,cut=ts+3,screen={m:"eligible"}))
        # This synthetic fixture compresses candidate preparation but keeps the time ordering.
        a.feed(rec("sample",4.5,mint=m,eligible=["strength_pool","strength_repeat"],problem="impact"))
        rate=shift(self.rate,delta)
        rate["sent"]=ts+4.5
        a.feed(rec("rate",4.7,mint=m,rate=rate,origin=60))
        a.feed(rec("features",5,mint=m,metadata=None,amount=self.req["amount"],principal=self.price.principal_raw,
            policies=costs(self.book,self.req,self.price.principal_raw,self.by),hint=hint(r,True),decimals=6))
        ticket=rec("ticket",11.05,row=shift(self.paper,delta),at=ts+11,completed=ts+11.01,mint=m,decimals=6,rate=rate,
           principal=self.price.principal_raw,watch=True,selected=["strength_pool","strength_repeat"],
           analysis=self.proof,pair=shift(self.pair,delta),policies=self.policies,status="ok")
        return a,ticket
    def test_rejected_corruption(self):
        for label in ("size","vote","route","timing","score","units"):
            a,t=self.data()
            if label=="size":t["principal"]-=1
            if label=="vote":t["row"]["yes"].append("WHALE_TRACKER")
            if label=="route":t["pair"]["reverse"]["impact"]=1.01
            if label=="timing":t["at"]+=26
            if label=="score":t["selected"]=[]
            if label=="units":t["decimals"]=8
            with self.assertRaises(ValueError,msg=label):a.feed(t)
    def test_books_and_missing_sale(self):
        a,t=self.data()
        a.feed(t)
        self.assertEqual(len(a.pending),2)
        self.assertEqual(a.tickets[(t["cycle"],self.m,t["principal"])],t)
        self.assertEqual(summary(a)["pairs"],1)
        for policy in POLICIES:
            book=simulate(a,15,MAIN,policy,t["at"]+2000,None)
            self.assertEqual(book["bought"],1)
            self.assertIsNone(book["net"])
            self.assertEqual(book["unresolved"],1)
            self.assertIsNone(book["sol_change"])
            self.assertFalse(book["lead"])
        with self.assertRaises(ValueError):a.feed(dict(kind="complete",saved=CLOSE+15,status="finished",
                                network=7,marks=0,minutes=0,pending=0))
    def test_machine_uses_actual_costs_and_no_funded_account_assumption(self):
        from eight_replay import projection,forecasts,text_verdicts
        a,t=self.data()
        a.feed(t)
        for p in POLICIES:
            x=projection(a,t,p)
            self.assertEqual(x["principal"],.700863)
            self.assertAlmostEqual(x["debit"]+x["fee"],t["policies"][p]["threshold"])
            self.assertAlmostEqual(x["setup"],t["policies"][p]["setup"])
        with patch("eight_replay.histories",return_value={}):
            doc=forecasts(t["saved"]+1,a)
        self.assertIn("5m history unavailable",text_verdicts(doc))
        self.assertEqual(doc["summary"]["paths"],0)
        self.assertFalse(doc["diagnostics"])
    def test_voter_replay_and_omitted_gate(self):
        for corrupt in ("no","voter","deadline","quote duration"):
            a,t=self.data()
            key=t["cycle"],t["mint"]
            dt=int(OPEN+800-self.r["at"])
            a.samples[key]["metrics"]=shift(metrics(self.c),dt)
            a.strict=True
            if corrupt=="no":
                a.feed(t)
                self.assertTrue(a.tickets)
                continue
            if corrupt=="voter":
                t["row"]["yes"].remove("EXIT_MANAGER")
                t["analysis"]=score(t["row"],a.candidates[key]["hist"],t["at"],set())
                t["selected"]=[]
                t["watch"]=False
            if corrupt=="deadline":
                t["completed"]+=21
                t["saved"]+=21
            if corrupt=="quote duration":
                t["pair"]["reverse"]["sent"]=t["pair"]["buy"]["received"]
                t["pair"]["reverse"]["received"]=t["pair"]["reverse"]["sent"]+6.5
                t["at"]+=3
                t["saved"]+=3
                t["completed"]+=3
            with self.assertRaises(ValueError):a.feed(t)
    def test_matching_controls(self):
        a=SimpleNamespace(strict=True,complete="finished",pending={},errors={},tickets={1:True},
                           candidates={1:True},finished={1})
        ctrl=dict(approach="pip",policy="shared",horizon=15,net=None,bought=0,closed=0,unresolved=0,criteria={"gain":False})
        alt=dict(ctrl,approach=MAIN,criteria={"gain":True},net=.25,bought=5,closed=5)
        pair_controls(a,[ctrl,alt])
        self.assertTrue(alt["lead"])
        self.assertFalse(ctrl["lead"])
        ctrl.update(bought=2,closed=1,unresolved=1)
        pair_controls(a,[ctrl,alt])
        self.assertFalse(alt["lead"])
        ctrl.update(closed=2,unresolved=0,net=.3)
        pair_controls(a,[ctrl,alt])
        self.assertFalse(alt["lead"])
        ctrl.update(net=0)
        a.errors={"failed":1}
        pair_controls(a,[ctrl,alt])
        self.assertFalse(alt["lead"])
    def test_upstream_sunset(self):
        x=Upstream(SMALL)
        x.ready=True
        x.current=dict(cycle=8,saved=SMALL_END-4,picked=None)
        self.assertFalse(x.free(42,SMALL_END+20))
        self.assertTrue(x.free(42,SMALL_END+36))
        x.due[123]=SMALL_END+50
        self.assertFalse(x.free(42,SMALL_END+36))
        x.due.clear()
        x.next=SMALL_END+300
        self.assertFalse(x.free(42,SMALL_END+90))
        x.dead=True
        self.assertFalse(x.free(42,SMALL_END+1200))
    async def test_dex_confirmation_priority(self):
        e=Eight()
        with patch("eight_stream.off",return_value=True),patch.object(e,"clear",return_value=False),\
          patch("eight_stream.load",return_value={"cycle":42}),patch("eight_stream.time.time",return_value=OPEN+1):
            e.samples.sale=True
            self.assertIsNone(await e.spot.get(self.r,self.pair["reverse"]))
            self.assertEqual(e.spot.n,0)
            with patch.object(e,"clear",return_value=True):
                e.samples.sale=False
                self.assertFalse(e.spot.allowed(42,8))
                e.samples.sale=True
                self.assertTrue(e.spot.allowed(42,8))
    def test_omitted_sale_is_not_a_buy(self):
        a,t=self.data()
        a.feed(t)
        t["watch"]=False
        self.assertEqual(simulate(a,15,MAIN,"shared",t["saved"]+500,None)["bought"],0)
    def test_complete_path(self):
        a,t=self.data()
        a.feed(t)
        b=t["pair"]["buy"]
        due=b["sent"]+900
        receipt=dict(kind="resale",cycle=t["cycle"],principal=t["principal"],mint=self.m,pair=self.r["pair"],
          due=due,saved=due+7,status="ok",horizon=15,quantity=b["minimum"],
          measurement=dict(status="ok",sent=due+5,received=due+5.3,raw=b["minimum"],minimum=826000,impact=.6),
          rates=dict(self.rate,sent=due+.2,at=due+.9),
          mark=dict(mint=self.m,pair=self.r["pair"],quote=self.r["quote_mint"],venue=self.r["dex_id"],
               sent=due+5.4,received=due+6,price=826000/b["minimum"]))
        bad=deepcopy(receipt)
        bad["measurement"]["raw"]+=1
        with self.assertRaises(ValueError):a.feed(bad)
        a.feed(receipt)
        stable=SimpleNamespace(path=lambda r,s,z:("ok",[{"l":.001},{"l":.001},{"l":.001}]))
        gap=SimpleNamespace(path=lambda r,s,z:("minute gap",[]))
        down=SimpleNamespace(path=lambda r,s,z:("ok",[{"l":.001},{"l":.0002},{"l":.001}]))
        for p in POLICIES:
            for src in (down,gap):
                self.assertIsNone(simulate(a,15,MAIN,p,due+20,src)["net"])
            ok=simulate(a,15,MAIN,p,due+20,stable)
            self.assertEqual(ok["closed"],1)
            self.assertEqual(ok["unresolved"],0)
            self.assertAlmostEqual(ok["net"],.826-self.policies[p]["threshold"])
            self.assertAlmostEqual(ok["stress"],ok["net"]-.00826)
            self.assertAlmostEqual(ok["sol_change"],0)
            self.assertFalse(ok["lead"])

if __name__=="__main__":unittest.main()
