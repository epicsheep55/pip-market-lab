"""Entirely synthetic. Transport is replaced before every test."""
import contextlib
import datetime as dt
from decimal import Decimal
import email.message
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import model,pages,run,outcome
from independent import rules

def row(i,**kwargs):
    r=dict(id=str(i),nameid="asset-"+str(i),symbol="A"+str(i),rank=i,price_usd="3.00",
           market_cap_usd="100000000",volume_24h_usd="10000000",
           percent_change_1h="0.2",percent_change_24h="5",percent_change_7d="3")
    return r|kwargs

def dataset(k,at,n=2000):
    start=k*100
    return dict(data=[row(t+1) for t in range(start,min(n,start+100))],
        meta=dict(start=start,limit=100,total=n,next_start=start+100 if n>start+100 else None,
                  synced_at=dt.datetime.fromtimestamp(at/1000,dt.timezone.utc).isoformat().replace("+00:00","Z")))

def fake_obs(*a):
    data=[model.normalize(d,0) for d in a]
    return dict(slot="0050",status="complete",rows=data,pages=[],begin=0,finish=1,attempted=1,
        halted=None,screen=model.screen(data))

class Response:
    def __init__(self,status=200,body=b"{}",headers=()):
        self.headers=email.message.Message()
        self.headers["Content-Type"]="application/json"
        for k,v in headers:
            self.headers[k]=v
        self.status=status
        self.body=body
    def getheader(self,key): return self.headers.get(key)
    def read(self,length): return self.body[:length]

class Synthetic(unittest.TestCase):
    def setUp(self):
        self.stack=contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        enter=self.stack.enter_context
        self.net=enter(patch.object(pages.http.client,"HTTPSConnection",side_effect=AssertionError("offline")))
        self.t=run.FIRST-240000
        self.live=lambda:self.t
        self.read=[]
        self.t0=None
        self.count=2000
        self.reject=None
        self.lag=0
        self.proxy=enter(patch.object(pages,"bounded",side_effect=self.bounded))
        enter(patch.object(pages,"elapsed",side_effect=self.live))
        enter(patch.object(pages.time,"sleep",side_effect=self.fastforward))
        for mod in (pages,run,outcome):
            enter(patch.object(mod,"ms",side_effect=self.live))
        tmp=Path(enter(tempfile.TemporaryDirectory(dir=HERE))).resolve()
        for file in run.FILES:
            q=tmp/file
            q.parent.mkdir(parents=True,exist_ok=True)
            q.write_bytes(b"dummy\n")
        enter(patch.object(run,"HERE",tmp))
        enter(contextlib.redirect_stdout(io.StringIO()))

    def fastforward(self,seconds):
        self.t+=round(1000*seconds)

    def bounded(self,k,budget):
        self.read.append((k,self.t))
        self.t+=150
        if k==self.reject:
            raise pages.Stop("http_429")
        return pages.encode(dataset(k,self.t-self.lag,self.count))

    def test_endpoint(self):
        self.assertEqual(pages.request_path(0),"/api/v2/tickers/?start=0&limit=100")
        self.assertEqual(pages.request_path(19),"/api/v2/tickers/?start=1900&limit=100")
        for k in (True,-1,20,"../12"):
            with self.assertRaises(pages.Stop):pages.request_path(k)
        self.net.side_effect=None
        c=self.net.return_value
        c.getresponse.return_value=Response()
        self.assertEqual(pages.opened(0),b"{}")
        self.net.assert_called_once_with("api.coinlore.net",timeout=6)
        self.assertEqual(c.request.call_args.args,("GET",pages.request_path(0)))
        self.assertEqual(list(c.request.call_args.kwargs["headers"]),["Accept-Encoding","Accept","User-Agent"])
        c.close.assert_called_once()

    def test_restrictions(self):
        self.net.side_effect=None
        bad=[Response(s) for s in (202,301,302,304,400,401,402,403,404,407,418,429,451,500,503)]
        for field in ("Retry-After","Location","WWW-Authenticate","Proxy-Authenticate","CF-Mitigated",
                      "Content-Encoding","Content-Length"):
            bad.append(Response(headers=[(field,"12")]))
        bad.extend([Response(body=b""),Response(body=b"*"*(pages.MAX+1)),
                    Response(headers=[("Content-Length","2"),("Content-Length","2")]),
                    Response(headers=[("Content-Length","2"),("Transfer-Encoding","chunked")])])
        for res in bad:
            self.net.return_value.getresponse.return_value=res
            with self.assertRaises(pages.Stop):pages.opened(1)
        self.assertEqual(self.net.call_count,len(bad))

    def test_bad_json(self):
        for blob in (b'{"a": 1,"a": 2}',b'{"a": NaN}',b'{"a": Infinity}',b'\xff',b'{}',b'{"error":"403"}'):
            with self.assertRaises((pages.Stop,ValueError)):pages.decode(blob,0)
        for k in ("start","limit","next_start","total","synced_at"):
            doc=dataset(0,self.t)
            del doc["meta"][k]
            with self.assertRaises(pages.Stop):pages.decode(pages.encode(doc),0)
        for k,value in (("start",True),("limit",99),("start",100),("total",1),("next_start",200),
                        ("next_start",None),("synced_at","2026-12-29T12:00:00"),("currency","EUR"),
                        ("warning","rate"),("error",None)):
            doc=dataset(0,self.t)
            doc["meta"][k]=value
            with self.assertRaises(pages.Stop):pages.decode(pages.encode(doc),0)

    def test_canonical(self):
        for value,correct in [(True,None),(Decimal("NaN"),None),("inf",None),("1E+81",None),
                ("0.0100","0.01"),("9E-81",None),("1111111111111111111111111111111111111111111111111",None),
                ("0e300","0"),("-0","0"),("-1e-2","-0.01"),("1e80","1"+"0"*80)]:
            self.assertEqual(model.number(value),correct)
        normalized=model.normalize(row(1,nameid="Asset",symbol="abc",price_usd="1.2e-6"),0)
        self.assertEqual((normalized["slug"],normalized["symbol"],normalized["price"]),("asset","ABC","0.0000012"))
        for obj in (row(1,rank=False),row(1,symbol="a <b>"),row(1,id="23e1"),row(1,nameid="ss/q"),None):
            self.assertEqual(fake_obs(obj)["screen"]["counts"],{"identity":1})
        for k,v,why in [("is_active",False,"inactive"),("delisted",True,"inactive"),("status","suspended","inactive"),
                ("price_usd","0","price"),("volume_24h_usd",None,"missing"),("volume_24h_usd","0","depth"),
                ("market_cap_usd","99999999","depth"),("percent_change_24h","0.24","movement"),
                ("percent_change_1h","5","eligible"),("percent_change_1h","5.001","movement")]:
            self.assertEqual(fake_obs(row(1,**{k:v}))["screen"]["counts"],{why:1})

    def test_duplicates(self):
        x=fake_obs(row(1),row(1),row(2,symbol="ABC"),row(3,symbol="abc"),row(4,rank=6),row(6))
        self.assertEqual(x["screen"]["counts"],dict(duplicate=2,collision=2,rank=2))
        self.assertEqual(x["screen"],rules.screen(x["rows"]))

    def test_selection(self):
        x=fake_obs(row(2),row(11),row(1),row(101,percent_change_7d="30"),
               row(12,volume_24h_usd="10000001"),row(13),row(14))
        self.assertEqual(x["screen"]["picks"]["broad"],["101","12","1","2","11"])
        self.assertEqual(x["screen"]["picks"]["liquid"],["12","1","2","11","13"])
        self.assertEqual(x["screen"],rules.screen(x["rows"]))

    def test_cost_and_identity(self):
        start=fake_obs(row(1),row(2),row(3))
        end=fake_obs(row(1,price_usd="6",volume_24h_usd=None),row(2,symbol="ALIAS"))
        self.assertEqual(model.compare(start,end),rules.compare(start,end))
        b=model.compare(start,end)["broad"]
        self.assertIsNone(b["net20"])
        self.assertEqual(b["legs"][0]["net20"],"615.049900")
        self.assertEqual([leg["status"] for leg in b["legs"]],["matched","changed","missing"])
        self.assertEqual(model.compare(start,start)["core"]["net50"],"-18.507463")
        self.assertEqual(model.compare(start,None)["core"]["state"],"unknown")
        self.assertEqual(model.compare(fake_obs(),end)["liquid"]["state"],"idle")

    def test_recap(self):
        first=fake_obs(row(1),row(2))
        second=fake_obs(row(1,price_usd="6"),row(2,price_usd="2"))
        third=fake_obs(row(2,price_usd="1.5"))
        h={"slots":["0000","0200","0300"],"visits":[first,second,third],"schedule":"p","head":"h","halted":None}
        report=outcome.analyze(h,3)
        b=report["summary"]["broad"]
        self.assertEqual(b["contributors"][0]["id"],"1")
        self.assertEqual(b["detractors"][0]["id"],"2")
        self.assertEqual(b["matched"],3)
        self.assertEqual(b["missing"],1)
        self.assertIsNone(b["complete_sequence"]["gross"])
        self.assertEqual(report["paired"]["broad_minus_core"]["pairs"],1)
        self.assertEqual(report["paired"]["broad_minus_core"]["difference"]["net20"],"0.000000")
        h["visits"][-1]=fake_obs(row(2))
        self.assertEqual(outcome.analyze(h,3)["summary"]["broad"]["detractors"],[])

    def test_schedule(self):
        for a in (["0000"],["0045","0100"],["0900","0900"],["0000","2400"],["0100","2355"],
                  ["0000","xx00"],["0000","0001"],["1400","0000"]):
            with self.assertRaises(pages.Stop): run.lock(a)
        seal=run.lock(["0000","0100"])
        with self.assertRaises(FileExistsError):run.lock(["0000","0100"])
        with self.assertRaises(pages.Stop):run.visit("0000",seal)
        self.t=run.FIRST+1000
        with self.assertRaises(pages.Stop):run.visit("0000","0"*64)
        with self.assertRaises(pages.Stop):run.main(["visit","0000",seal])
        self.t+=300000
        with self.assertRaises(pages.Stop):run.visit("0000",seal)
        self.assertFalse(self.read)

    def test_complete(self):
        seal=run.lock(["0000","0100"])
        self.t=run.FIRST+5000
        run.visit("0000",seal)
        current=run.history()
        self.assertEqual(current["visits"][0]["status"],"complete")
        self.assertEqual(current["visits"][0]["screen"]["distinct"],2000)
        self.assertEqual(len(self.read),20)
        self.assertTrue(all(y[1]-x[1]>=1650 for x,y in zip(self.read,self.read[1:])))
        with self.assertRaises(pages.Stop):outcome.measure(current["head"],True)
        with self.assertRaises(pages.Stop):run.visit("0000",current["head"])
        self.t=run.FIRST+3601000
        with self.assertRaises(pages.Stop):run.visit("0100",current["head"])
        self.t+=10000
        run.visit("0100",current["head"])
        h=run.history()
        with self.assertRaises(pages.Stop):outcome.measure(current["head"],True)
        obj=outcome.measure(h["head"],True)
        self.assertEqual(obj["summary"]["core"]["matched"],5)
        self.assertEqual(obj["summary"]["broad"]["complete_sequence"]["net20"],"-12.375250")
        self.assertEqual(len(self.read),40)
        self.net.assert_not_called()

    def test_stale_or_truncated(self):
        self.lag=601000
        self.assertEqual(pages.fetch()["status"],"unknown")
        self.lag=-31000
        self.assertEqual(pages.fetch()["status"],"unknown")
        self.lag=0
        self.count=199
        x=pages.fetch()
        self.assertEqual((x["status"],len(x["rows"]),x["attempted"]),("unknown",199,2))
        self.assertEqual(x["screen"]["picks"]["broad"],[])
        run.check_read(x)
        x["pages"][0]["total"]=7
        with self.assertRaises(pages.Stop):run.check_read(x)

    def test_halt(self):
        seal=run.lock(["0000","0100","0200"])
        self.t=run.FIRST+1000
        self.reject=3
        run.visit("0000",seal)
        state=run.history()
        self.assertEqual(state["halted"],"http_429")
        self.assertEqual(state["visits"][0]["screen"]["picks"]["liquid"],[])
        self.t+=3600000
        with self.assertRaises(pages.Stop):run.visit("0100",state["head"])
        self.assertEqual(len(self.read),4)
        obj=outcome.measure(state["head"],True)
        self.assertEqual(obj["summary"]["broad"]["states"],dict(unknown=2))

    def test_interruption(self):
        pin=run.lock(["0100","0210"])
        self.t=run.clock("0100")+2000
        run.save("Claim-0100.json",{"at":self.t,"slot":"0100","previous":pin,"schedule":pin})
        h=run.history()
        self.assertEqual(h["halted"],"claim_without_receipt")
        self.t=run.clock("0210")+1000
        with self.assertRaises(pages.Stop):run.visit("0210",h["head"])
        self.assertEqual(self.read,[])

    def test_deadlines_and_null_sync(self):
        def too_late(k,budget):
            self.t+=budget+1
            return pages.encode(dataset(k,self.t))
        self.proxy.side_effect=too_late
        x=pages.fetch()
        self.assertEqual((x["halted"],x["attempted"]),("deadline",1))
        def stale(k,budget):
            src=dataset(k,self.t)
            if k==17: src["meta"]["synced_at"]=None
            return pages.encode(src)
        self.proxy.side_effect=stale
        x=pages.fetch()
        self.assertEqual((x["status"],x["attempted"]),("unknown",20))
        run.check_read(x)
        x["rows"][0]["volume"]="1000.000"
        with self.assertRaises(ValueError):run.check_read(x)

    def test_safe_paths(self):
        for name in ("../escape", "..", "independent/../../outer"):
            with self.assertRaises(pages.Stop):run.full(name)
        for slot in ("../a","0215x","0215.0","215","٢٣١١","2400",None):
            with self.assertRaises(pages.Stop):run.clock(slot)
        self.assertFalse(self.read)

    def test_missing_period(self):
        pin=run.lock(["0010","0200","0300"])
        self.t=run.clock("0010")+2000
        self.count=12
        run.visit("0010",pin)
        head=run.history()["head"]
        self.t=run.clock("0300")+2000
        run.visit("0300",head)
        h=run.history()
        self.assertEqual(outcome.measure(h["head"],True)["summary"]["core"]["states"],dict(unknown=2))
        outcome.main(["final",h["head"]])
        outcome.main(["final",h["head"]])
        self.assertTrue(run.full("Final.json").is_file())
        self.assertEqual(len(self.read),2)

    def test_missing_and_mutation(self):
        pin=run.lock(["0010","0200","0300"])
        self.count=50
        self.t=run.clock("0200")+1000
        run.visit("0200",pin)
        h=run.history()
        self.assertIsNone(h["visits"][0])
        self.assertIsNone(h["halted"])
        self.t=run.clock("0300")+2000
        p=run.full("Visit-0200.json")
        data=pages.parse(p.read_bytes())
        data["rows"][0]["price"]="1"
        p.write_bytes(pages.encode(data))
        with self.assertRaises(pages.Stop):run.visit("0300",h["head"])
        self.assertEqual(len(self.read),1)
        run.full("model.py").write_bytes(b"changed")
        with self.assertRaises(pages.Stop):run.history()

if __name__=="__main__":
    run.isolated()
    unittest.main(verbosity=2)
