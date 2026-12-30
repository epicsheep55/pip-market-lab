"""Offline, artificial fixtures only. No network access is required or permitted."""
import copy, datetime as dt, email.message, email.utils, io, tempfile
from contextlib import redirect_stdout
from pathlib import Path
import unittest
from unittest import mock
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import visit as v
import screen as s

T0=int(dt.datetime(2026,12,29,4,40,tzinfo=dt.timezone.utc).timestamp()*1000)
CUR="opaque+abc?chain=2/>&[]%25=xx"
STD,CP,CL=s.PROGRAMS

def ident(x):
    num=2**248+x
    out=""
    while num:
        num,r=divmod(num,58)
        out=s.ALPHABET[r]+out
    return out

def tok(m,symbol="T1",decimals=6,p=s.CLASSIC):
    return dict(chainId=101,programId=p,address=m,decimals=decimals,symbol=symbol)

def pool(i=1,base=None,usd=s.USDC,vol=5000,tvl=25000):
    if base is None:
        base=i
    label,d,_=s.QUOTES[usd]
    return dict(id=ident(i), type="Standard",programId=STD,day={"volume":vol},tvl=tvl,
                mint1=tok(ident(base+10000),"X"+str(base)), mint2=tok(usd,label,d))

def pack(n=1,rows=None,cur=CUR):
    return v.enc(dict(id=f"00000000-0000-4000-8000-{n:012d}",success=True,
              data={"nextPageId":cur,"data":[pool(n)] if rows is None else rows}))

def date(ms):
    return email.utils.formatdate(ms//1000,usegmt=True)

class Feed:
    def __init__(self,bodies,age=None,offset=0,lag=101):
        self.bodies=bodies
        self.age=age
        self.offset=offset
        self.lag=lag
        self.sent=[]
        self.start=self.ms=T0
    def time(self):
        return self.ms
    def sleep(self,t):
        self.ms+=round(t*1000)
    def read(self,cursor):
        i=len(self.sent)
        self.sent.append((self.ms,cursor))
        reply=self.bodies[i]
        self.ms+=self.lag
        if isinstance(reply,Exception):
            raise reply
        return reply,[date(self.ms+self.offset)],([] if self.age is None else [self.age])
    def trial(self,guard=lambda:None):
        return v.produce({"attempts":0,"pages":[]},self.read,guard,self.time,self.time,self.sleep)

class Screen(unittest.TestCase):
    def test_valid_programs_orientation(self):
        for i,(program,kind) in enumerate(s.PROGRAMS.items()):
            for quote in s.QUOTES:
                r=pool(i,usd=quote)
                r.update(programId=program,type=kind)
                if quote==s.WSOL:
                    r["mint2"]["symbol"]="SOL"
                r["mint1"]["programId"]=s.EXTENDED
                r["mintA"],r["mintB"]=r.pop("mint2"),r.pop("mint1")
                item=s.screen([r])["shortlist"][0]
                self.assertEqual(item["mint"],ident(i+10000))
                self.assertEqual(item["quote_mint"],quote)
                self.assertEqual(item["quote"],s.QUOTES[quote][0])
                self.assertEqual(item["token_program"],"Token-2022")
    def test_denials(self):
        for name,values in (("symbol",["USDC","usdc","UsDt","SOL","wSOL","–","§","א","<script>","=SUM","x/y","x y","x\u0000","X"*17]),
                           ("address",["1"*32,s.CLASSIC,STD,ident(1),"abc","9"*44,5,True,None]),
                           ("chainId",[True,1,None,"101",101.0]),("programId",[None,[],STD]),("decimals",[-1,19,True,"6"])):
            for value in values:
                with self.subTest(name=name,v=value):
                    r=pool()
                    if name=="address" and value=="9"*44:
                        value="z"*44
                    r["mint1"][name]=value
                    self.assertEqual(s.screen([r])["shortlist"],[])
    def test_denied_quotes(self):
        r=pool()
        r["mint1"]=tok(s.USDT,"USDT")
        self.assertEqual(s.screen([r])["excluded"],{"quote_pair":1})
        for key,value in [("symbol","USD"),("programId",s.EXTENDED),("decimals",5)]:
            r=pool()
            r["mint2"][key]=value
            self.assertEqual(s.screen([r])["excluded"],{"quote_metadata":1})
    def test_bad_pool(self):
        for bad in (None,True,[],{},dict(id=ident(1)),pool()|{"type":"Stable"},
                    pool()|{"mintA":None},pool()|{"programId":"other"},
                    pool()|{"id":s.USDT},pool()|{"day":{"volumeQuote":20000}}):
            self.assertEqual(s.screen([bad])["unique_bases"],0)
    def test_alias_conflict(self):
        a,b,c=pool(1),pool(2,1),pool(3)
        c["mint1"]["symbol"]="X1"
        b["mint1"]["decimals"]=7
        b["day"]={}
        r=s.screen([a,b,c])
        self.assertEqual(r["excluded"],{"conflict":2})
        r=s.screen([a,c])
        self.assertEqual(r["mints_with_shared_symbol"],2)
        self.assertEqual(len(r["shortlist"]),2)
        r=s.screen([a,c,{"id":a["id"]}])
        self.assertEqual(r["excluded"],{"duplicate_pool":2})
        self.assertEqual(r["duplicate_pool_ids"],1)
    def test_numbers(self):
        rows=[pool(i,tvl=n) for i,n in enumerate([0,9999.99,"10000",-1,None,False,
                        float("nan"),float("inf"),10**15+1,s.Decimal("1e40")])]
        self.assertEqual(s.screen(rows)["eligible_pools"],0)
        self.assertEqual(s.screen([pool(1,vol=999.99)])["eligible_pools"],0)
        self.assertEqual(s.screen([pool(1,vol=1000,tvl=10000)])["eligible_pools"],1)
    def test_alias_across_pages(self):
        a,b=pool(1),pool(2)
        a["mint1"]["address"]=b["id"]
        r=s.screen([a,b])
        self.assertEqual(r["excluded"],{"alias":2})
        self.assertEqual(r["shortlist"],[])
        a["day"]={}
        r=s.screen([b,a,pool(42)])
        self.assertEqual(r["excluded"],{"alias":2})
        self.assertEqual(r["unique_bases"],1)
    def test_rank(self):
        r=s.screen([pool(2,1),pool(1),pool(3,1,vol=7000),pool(4,1,tvl=30000),pool(5,tvl=30001)])
        self.assertEqual((r["unique_bases"],r["other_pools_for_same_base"]),(2,3))
        self.assertEqual([i["pool"] for i in r["shortlist"]],[ident(5),ident(4)])
        p=[pool(3),pool(2),pool(1)]
        p[1]["tvl"]=s.Decimal("25000.00000000000000000000000000000001")
        self.assertEqual(s.screen(p)["shortlist"][0]["pool"],ident(2))
        self.assertEqual(s.screen(p),s.screen(list(reversed(p))))
    def test_freshness(self):
        for field in s.TIMES:
            for value in (None,True,"0",T0-120001,T0+5001,0):
                self.assertEqual(s.screen([pool()|{field:value}],T0)["unique_bases"],0)
            for value in (T0-120000,T0+5000,T0//1000):
                out=s.screen([pool()|{field:value}],T0)
                self.assertEqual(out["reported_time_unknown"],0)
                self.assertEqual(out["unique_bases"],1)
        self.assertEqual(s.screen([pool()])["reported_time_unknown"],1)
        self.assertEqual(s.screen([pool()|{"updatedAt":T0}])["eligible_pools"],0)
    def test_oversized(self):
        with self.assertRaises(v.Reject):s.screen([pool()]*2001)

class PageTests(unittest.TestCase):
    def test_many(self):
        a=[pool(i) for i in range(1000)]
        b=[pool(i,base=i-500) for i in range(1000,2000)]
        f=Feed([pack(1,a),pack(2,b,None)])
        r=f.trial()
        self.assertEqual(r["status"],"two_pages")
        self.assertEqual((r["rows"],r["eligible_pools"],r["unique_bases"],r["other_pools_for_same_base"]),(2000,2000,1500,500))
        self.assertEqual(len(r["shortlist"]),20)
        self.assertFalse(r["eligible_to_trade"])
        self.assertEqual([c for t,c in f.sent],[None,CUR])
        self.assertGreaterEqual(f.sent[1][0]-f.sent[0][0],v.MINWAIT+f.lag)
        self.assertNotIn(CUR,v.enc(r).decode())
    def test_end(self):
        r=Feed([pack(cur=None)]).trial()
        self.assertEqual((r["status"],r["attempts"]),("one_page_only",1))
        r=Feed([pack(1),pack(2,cur="3rd")]).trial()
        self.assertEqual((r["status"],r["attempts"],r["more_available"]),("two_pages",2,True))
    def test_trouble(self):
        for data in [TimeoutError("irrelevant"),OSError("private"),ValueError("message"),b'{}',b'{"data":1,"data":2}',b'{"v":NaN}',
                     b'bad',b"\xff",b'{"success":false}',pack(rows=[{}]),pack(rows=[]),pack(cur="bad\n"),pack(rows=[pool()]*1001)]:
            f=Feed([data,pack(2)])
            r=f.trial()
            self.assertEqual((r["attempts"],r["status"],r["rows"]),(1,"stopped",None))
            self.assertFalse(r["shortlist"])
            self.assertNotIn("private",v.enc(r).decode())
    def test_curve(self):
        for data in [pack(1,cur=None),pack(2,cur=CUR),pack(2,[pool(1)],None),TimeoutError()]:
            f=Feed([pack(),data])
            r=f.trial()
            self.assertEqual((r["attempts"],r["status"],r["rows"]),(2,"stopped",None))
            self.assertEqual(r["shortlist"],[])
    def test_when_denied_in_between(self):
        def interlock():
            if f.sent:raise v.Reject("denied")
        f=Feed([pack(),pack(2,cur=None)])
        self.assertEqual(f.trial(interlock)["reason"],"denied")
        self.assertEqual(len(f.sent),1)
    def test_date(self):
        self.assertEqual(v.date_ms([date(T0-30000)],["90"],T0,T0+2000),T0-90000)
        self.assertEqual(v.date_ms([date(T0-4000)],["1"],T0,T0+2000),T0-4000)
        self.assertEqual(v.date_ms([date(T0+5000)],[],T0,T0+2000),T0)
        for d,a in [([],[]),([date(T0)]*2,[]),([date(T0)],["0"]*2),([date(T0)],["91"]),
                   ([date(T0+6000)],[]),([date(T0-120000)],[]),([date(T0)],["01"])]:
            with self.assertRaises(v.Reject):v.date_ms(d,a,T0,T0+1000)
        f=Feed([pack(),pack(2,cur=None)],offset=-119000)
        self.assertEqual(f.trial()["reason"],"stale_combined")
    def test_location(self):
        self.assertEqual(v.location(None),"/pools/info/list-v2?size=1000&sortField=liquidity&sortType=desc")
        self.assertEqual(v.location(CUR).count("?"),1)
        self.assertNotIn(CUR,v.location(CUR))
        for c in (True,1," ","bad\n","💸","a"*513,"bad\t"):
            with self.assertRaises(v.Reject):v.location(c)
    def test_time(self):
        for bound in range(60):
            t=T0//3600000*3600000+bound*60_000
            if 9<=bound<=22:
                with self.assertRaises(v.Reject):v.window(t)
            else:v.window(t)
        self.assertEqual(Feed([pack()],lag=20001).trial()["status"],"stopped")
    def test_shape(self):
        for raw in [b'{"a":0.1e-901}',b'{"a":Infinity}',b'{"a":-Infinity}',b'{"a":NaN}',b'{"v":1,"v":2}']:
            with self.assertRaises(v.Reject):v.untrusted(raw)
        with self.assertRaises(v.Reject):v.parse(b'x'*(v.MAX+1),T0)

class HTTP(unittest.TestCase):
    def send(self,raw=None,status=200,extra=(),mime="application/json"):
        con=mock.Mock()
        resp=con.getresponse.return_value
        resp.status=status
        resp.headers=email.message.Message()
        resp.headers.add_header("Content-Type",mime)
        resp.headers.add_header("Date",date(T0))
        for k,value in extra:
            resp.headers.add_header(k,value)
        data=pack() if raw is None else raw
        resp.read1=io.BytesIO(data).read1
        with mock.patch.object(v.http.client,"HTTPSConnection",return_value=con) as open_tls:
            try:
                return v.fetch(None)
            finally:
                open_tls.assert_called_once_with("api-v3.raydium.io",timeout=8)
                con.request.assert_called_once_with("GET",v.location(None),headers={"Accept":"application/json","Accept-Encoding":"identity"})
                con.close.assert_called_once()
    def test_ordinary(self):
        self.assertEqual(self.send(),(pack(),[date(T0)],[]))
        self.assertEqual(self.send(extra=[("Content-Length",str(len(pack())))])[0],pack())
    def test_block(self):
        for code in (206,301,302,303,307,401,402,403,404,407,413,429,451,500,503):
            with self.assertRaises(v.Reject):self.send(status=code)
        for k,value in [("Location","/"),("Retry-After","0"),("WWW-Authenticate","a"),("Content-Length","400000000"),
                       ("Content-Length","1"),("Content-Type","application/json"),("Content-Encoding","gzip"),
                       ("Transfer-Encoding","identity"),("Proxy-Authenticate","")]:
            with self.assertRaises(v.Reject):self.send(extra=[(k,value)])
        with self.assertRaises(v.Reject):self.send(mime="text/html")
        with self.assertRaises(v.Reject):self.send(raw=b"")
        with self.assertRaises(v.Reject):self.send(raw=b'0'*(v.MAX+1))

class State(unittest.TestCase):
    def test_claim(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            lab=Path(tmp).resolve()
            here=lab/"teams/catalog"
            clock=lab/"clock"
            clock.mkdir()
            here.mkdir(parents=True)
            (clock/"Seal.json").write_bytes(b"test")
            for name in v.FILES:
                p=here/name
                p.parent.mkdir(exist_ok=True)
                p.write_bytes(b"sample")
            f=Feed([pack(),pack(2,cur=None)])
            with mock.patch.multiple(v,HERE=here,ROOT=lab,CLOCK=clock,PIN211=v.digest(b"test"),
                                     fetch=f.read,now=f.time,seconds=f.time),mock.patch.object(v.time,"sleep",f.sleep):
                pin=v.create("Freeze.json",dict(inputs=v.pinned(),freeze_ms=T0,clock=v.PIN211,review={}))
                with self.assertRaises(v.Reject):v.release(pin,"bad")
                with self.assertRaises(v.Reject):v.release("X","--public-clear")
                self.assertEqual(f.sent,[])
                v.release(pin,"--public-clear")
                rp=here/v.REPORT
                rpin=v.digest(rp.read_bytes())
                v.verify(pin,rpin)
                with self.assertRaises(v.Reject):v.release(pin,"--public-clear")
                self.assertEqual(len(f.sent),2)
                rp.write_bytes(rp.read_bytes()+b" ")
                with self.assertRaises(v.Reject):v.verify(pin,rpin)
                (here/v.FILES[0]).write_bytes(b"different")
                with self.assertRaises(v.Reject):v.lock(pin)
    def test_other_study(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab=Path(tmp).resolve()
            clock=lab/"clock"
            clock.mkdir()
            (clock/"Seal.json").write_bytes(b"fixture")
            with mock.patch.multiple(v,CLOCK=clock,ROOT=lab,PIN211=v.digest(b"fixture")):
                v.interlock()
                start=clock/"Start-00.json"
                start.write_bytes(v.enc({"index":0,"pin":v.PIN211}))
                with self.assertRaises(v.Reject):v.interlock()
                mark=v.digest(start.read_bytes())
                for denied in (True,False):
                    p=clock/"Visit-00.json"
                    p.write_bytes(v.enc(dict(marker=mark,index=0,halted=denied,quotes={})))
                    if denied:
                        with self.assertRaises(v.Reject):v.interlock()
                    else:
                        v.interlock()
if __name__=="__main__":
    with mock.patch("socket.getaddrinfo",side_effect=AssertionError("network forbidden")) as blocked:
        program=unittest.main(exit=False)
    blocked.assert_not_called()
    sys.exit(0 if program.result.wasSuccessful() else 1)
