"""No wallet operations or network in these tests."""
import unittest,io
from unittest.mock import AsyncMock,Mock,patch
from copy import deepcopy
from test_eight import shift
from test_smaller import example
from test_observation import simulated_pair
from continuity_read import *

def fixture():
    r,c,s,h,pk,rt,_=example()
    m=r["mint"]
    hist=[marked(dict(r,at=r["at"]-i,observed_at=r["observed_at"]-i,audit_at=r["audit_at"]-i,
           price=r["price"]*(1-i/30000)))for i in (660,330)]
    return r,c,s,hist,rt

def lanes(r,hist):
    m=r["mint"]
    cy=r["cycle"]
    t=r["at"]
    trio=[Witness(k)for k in(SMALL,PRIOR,EIGHT)]
    for v in trio:
        v.ready=True
        if v.path==PRIOR:
            v.ingest(dict(kind="error",saved=t-240,status="PermissionError",where="pathlib.py"))
        v.ingest(dict(kind="heartbeat",saved=t-95,network=3,marks=0))
        v.ingest(dict(kind="cycle",cycle=cy-2,saved=t-56,added=[],rows=[],picked=None))
        v.ingest(dict(kind="cycle",cycle=cy-1,saved=t-26,added=[],rows=[],picked=None))
        v.ingest(dict(kind="cycle",cycle=cy,saved=t+3,added=[],screen={m:"eligible"},
             rows=[dict(r,problem="impact")]if v.path==SMALL else [r],picked=m if v.path==SMALL else None))
    trio[0].history[m]=hist
    trio[0].ingest(dict(kind="skip",saved=t+3.1,cycle=cy,mint=m,status="earlier study"))
    return trio

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.r,_,_,self.h,_=fixture()
        self.cy=self.r["cycle"]
        self.m=self.r["mint"]
        delta=int(BEGIN+400-self.r["at"])
        self.r=shift(self.r,delta)
        self.lanes=lanes(self.r,shift(self.h,delta))
        self.t=self.r["at"]+6
    def test_source_alignment(self):
        q=self.lanes
        self.assertTrue(declined(q,self.cy,self.m,self.t))
        self.assertFalse(declined(q,self.cy-1,self.m,self.t))
        self.assertFalse(declined(q,self.cy,"other",self.t))
        self.assertFalse(declined(q,self.cy,self.m,self.t+40))
        q[1].current["rows"][0]["price"]*=1.002
        self.assertFalse(declined(q,self.cy,self.m,self.t))
    def test_activity(self):
        for at in range(3):
            for k,v in (("streak",2),("blocked",True),("next",self.t+10),("last_error",self.t-30),
                       ("dead",True),("last_pulse",self.t-620),("due",{1:self.t+5})):
                q=deepcopy(self.lanes)
                setattr(q[at],k,v)
                self.assertFalse(declined(q,self.cy,self.m,self.t),k)
        q=self.lanes
        q[1].local_errors=0
        self.assertFalse(declined(q,self.cy,self.m,self.t))
    def test_only_local_transient(self):
        for status,source in (("RuntimeError","pathlib.py"),("PermissionError","failure.py")):
            q=deepcopy(self.lanes)
            q[0].ingest(dict(kind="error",saved=self.t,status=status,where=source))
            self.assertTrue(q[0].blocked)
        self.lanes[2].ingest(dict(kind="error",saved=self.t,status="PermissionError",where="pathlib.py"))
        self.assertEqual(self.lanes[2].streak,0)
        self.assertFalse(self.lanes[2].blocked)
        self.assertFalse(declined(self.lanes,self.cy,self.m,self.t))
    def test_price_limit_and_priority(self):
        for x in (dict(kind="heartbeat",network=9,marks=0),dict(kind="heartbeat",network=4,marks=6),
                  dict(kind="sample",mint=self.m,cycle=self.cy)):
            q=deepcopy(self.lanes)
            q[2].ingest(dict(x,saved=self.t))
            self.assertTrue(q[2].blocked)
        for i in (1,2):
            q=deepcopy(self.lanes)
            q[i].current["picked"]=self.m
            self.assertFalse(declined(q,self.cy,self.m,self.t))
        self.lanes[0].extra_seen=True
        self.assertFalse(declined(self.lanes,self.cy,self.m,self.t))
    def test_unmatched_or_external(self):
        x=self.lanes[0]
        x.released=None
        for v in ("backoff","timing","busy"):
            x.ingest(dict(kind="skip",saved=self.t,cycle=self.cy,mint=self.m,status=v))
            self.assertFalse(x.released)
        self.assertGreaterEqual(x.next,self.t+1800)
    def test_read_backoff(self):
        fn=Mock(side_effect=[PermissionError(),PermissionError(),6])
        with patch("continuity_stream.time.sleep")as pause:
            self.assertEqual(read_local(fn),6)
            self.assertEqual(fn.call_count,3)
            self.assertEqual(pause.call_count,2)
        with self.assertRaises(FileNotFoundError):read_local(Mock(side_effect=FileNotFoundError()))
    def test_replay_controls(self):
        first=Checked(False)
        first.lanes=self.lanes
        first.feed(dict(kind="start",saved=BEGIN-140,start=BEGIN,end=CLOSE,protocol="test"))
        x=dict(kind="cycle",saved=self.t+.5,cut=self.t,at=self.r["at"],cycle=self.cy,
               screen={self.m:"eligible"},picked=self.m)
        second=deepcopy(first)
        second.lanes[0].released=None
        with self.assertRaises(ValueError):second.feed(x)
        first.feed(x)
        self.assertIn((self.cy,self.m),first.candidates)
        with self.assertRaises(ValueError):first.feed(x)
    def test_crosscheck_ticket_and_budget(self):
        r,c,s,h,rt=fixture()
        dt=int(BEGIN+400-r["at"])
        t=self.r["at"]
        a=Checked(False)
        a.lanes=self.lanes
        a.strict=True
        a.head=[None]*3
        a.feed(dict(kind="start",saved=BEGIN-100,start=BEGIN,end=CLOSE,protocol="test"))
        def rec(k,secs,**kw):
            return dict(kind=k,cycle=self.cy,saved=t+secs,**kw)
        a.feed(rec("cycle",3.5,picked=self.m,screen={self.m:"eligible"},at=t,cut=t+3.3))
        packet=shift(metrics(c),dt)
        a.feed(rec("sample",3.8,mint=self.m,eligible=[MAIN,"strength_repeat"],problem="impact",
                   metrics=packet,metrics_hash=fingerprint(packet),evidence_hash=s["evidence_hash"]))
        rate=shift(rt,dt)
        a.feed(rec("rate",4.8,mint=self.m,rate=rate,origin=60.))
        req,_,_,book,p,setup,eq=request_plan(60,rt,r,c,r["at"]+8)
        raw=p.principal_raw
        a.feed(rec("features",5.1,mint=self.m,metadata=None,amount=req["amount"],principal=raw,
                   hint=hint(r,True),decimals=6,policies=costs(book,req,raw,r["at"]+5)))
        pair=simulated_pair(r,raw)
        paper,proof,policies=asyncio.run(recompute(60,r,c,s,h,set(),rt,pair,6,r["at"]+11))
        a.feed(rec("ticket",11.08,mint=self.m,row=shift(paper,dt),pair=shift(pair,dt),principal=raw,
            decimals=6,policies=policies,analysis=proof,selected=[MAIN,"strength_repeat"],watch=True,
            at=t+11,completed=t+11.02,rate=rate,status="ok"))
        self.assertEqual(len(a.pending),2)
        self.assertEqual(len(a.tickets),1)
        x=summary(a,t+30)
        self.assertEqual(x["start"],BEGIN)
        self.assertEqual(x["quorums"],1)
        self.assertEqual(x["pending"],2)
    def test_preexisting_units(self):
        x=prior_units()
        self.assertEqual(len(x),7)
        self.assertEqual(Continuation().meta,x)
        self.assertEqual(Checked(False).known,x)
        data=load(ROOT/"continuity-units.json")
        data["rows"][0]["sources"][0]["decimals"]=4
        with patch("continuity_stream.load",return_value=data):
            with self.assertRaises(ValueError):prior_units()
    def test_late_entry(self):
        self.assertFalse(declined(self.lanes,self.cy,self.m,CLOSE))
        q=Checked(False)
        with self.assertRaises(ValueError):
            q.feed(dict(kind="start",saved=BEGIN,start=BEGIN,end=CLOSE,protocol="test"))
    def test_no_unbounded_charge(self):
        e=Continuation()
        self.assertEqual(e.samples.quota,168)
        self.assertEqual(e.spot.limit,40)
        k=Checked(False)
        k.feed(dict(kind="start",saved=BEGIN-140,start=BEGIN,end=CLOSE,protocol="test"))
        with self.assertRaises(ValueError):
            k.feed(dict(kind="heartbeat",saved=BEGIN+1,network=169,marks=0,minutes=0,pending=0))
    def test_timing_quiet(self):
        e=Continuation()
        e.lanes=self.lanes
        with patch.object(e,"poll"),patch("continuity_stream.time.time",return_value=self.t):
            self.assertTrue(e.clear(self.cy))
            e.tail.due["q"]=self.t+2
            self.assertFalse(e.clear(self.cy))
            e.tail.due.clear()
            e.tail.dead=True
            self.assertFalse(e.clear(self.cy))

class RecoveryVisit(unittest.IsolatedAsyncioTestCase):
    async def test_exact_sample(self):
        r,c,s,h,rt=fixture()
        now=r["at"]+11
        _,_,_,book,x,setup,eq=request_plan(60,rt,r,c,now)
        e=Continuation()
        e.log=io.StringIO()
        e.lanes=lanes(r,h)
        e.small,e.primary,e.last_study=e.lanes
        e.samples.usd=AsyncMock(return_value=rt)
        e.samples.pair=AsyncMock(return_value=simulated_pair(r,x.principal_raw))
        scan=dict(at=r["at"],cycle=r["cycle"],scans=[s])
        with patch("continuity_stream.BEGIN",r["at"]-20),patch("continuity_stream.time.time",return_value=now),\
           patch("continuity_stream.off",return_value=True),patch("continuity_stream.verify_rent",return_value=True),\
           patch.object(e,"clear",return_value=True):
            await e.visit(scan,[(r,c)])
        out=[json.loads(x)for x in e.log.getvalue().splitlines()]
        self.assertEqual([v["kind"]for v in out],["cycle","sample","rate","features","ticket"])
        self.assertEqual(out[-1]["principal"],700863)
        self.assertEqual(out[-1]["selected"],[MAIN,"strength_repeat"])
        self.assertEqual(len(e.transactions),2)
        self.assertEqual(e.samples.pair.await_count,1)
    async def test_adverse_or_lost_priority(self):
        r,c,s,h,rt=fixture()
        for tag in ("issuer","time","missing release","funds"):
            e=Continuation()
            e.log=io.StringIO()
            e.lanes=lanes(r,h)
            e.small,e.primary,e.last_study=e.lanes
            if tag=="issuer":e.flagged.add(r["mint"])
            if tag=="time":e.next_mint[r["mint"]]=r["at"]+300
            if tag=="missing release":e.small.released=None
            if tag=="funds":e.primary.current["picked"]=r["mint"]
            e.samples.usd=AsyncMock()
            with patch("continuity_stream.BEGIN",r["at"]-1),patch("continuity_stream.time.time",return_value=r["at"]+11):
                await e.visit(dict(cycle=r["cycle"],at=r["at"],scans=[s]),[(r,c)])
            e.samples.usd.assert_not_awaited()

if __name__=="__main__":unittest.main()
