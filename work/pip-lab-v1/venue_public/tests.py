"""PIP-216. Completely offline challenges. No requests leave this process."""
from pathlib import Path
import sys,unittest,unittest.mock as mock,tempfile,io,contextlib,datetime,email.message,decimal
sys.path.insert(0,str(Path(__file__).resolve().parent))
import collect as c

W=c.job('BNB',0)
def tick(i=0):return [str(c.BEGIN+i*3600),'9','11.5','12','8','4','42.4']
def msg(a):return c.enc(dict(code='200000',data=a))
class Reply:
    def __init__(self,status=200,body=msg([tick()]),extra=(),mime='application/json'):
        self.status=status
        self.body=body
        h=self.headers=email.message.Message()
        h['Content-Type']=mime
        for k,v in extra:h[k]=v
    def read(self,n):return self.body[:n]
    def getheader(self,h):return self.headers.get(h)
def capture(reply):
    with mock.patch.object(c.http.client,'HTTPSConnection') as h:
        con=h.return_value
        con.getresponse.return_value=reply
        out=c.readpage(W)
        con.request.assert_called_once_with('GET',W['path'],headers={'Accept':'application/json','Accept-Encoding':'identity'})
        con.close.assert_called_once_with()
        h.assert_called_once_with('api.kucoin.com',timeout=12)
        return out
class PriceTests(unittest.TestCase):
    def test_days(self):
        req=c.requests()
        self.assertEqual(63,len(req))
        self.assertEqual(len(set(x['path']for x in req)),63)
        self.assertEqual(c.BEGIN,int(datetime.datetime(2025,7,25,tzinfo=datetime.timezone.utc).timestamp()))
        self.assertEqual(c.END,int(datetime.datetime(2026,12,28,tzinfo=datetime.timezone.utc).timestamp()))
        self.assertEqual(req[0]['path'],'/api/v1/market/candles?symbol=BNB-USDT&type=1hour&startAt=1753401600&endAt=1758585599')
        self.assertEqual((req[-1]['stop']-req[-1]['start'])//3600,984)
        self.assertEqual([a['symbol']for a in req],['BNB','BTC','ETH','SOL','TAO','XRP','ZEC']*9)
        for s in c.SYMS:
            stamps=[x for r in req if r['symbol']==s for x in range(r['start'],r['stop'],3600)]
            self.assertEqual(stamps,list(range(c.BEGIN,c.END,3600)))
    def test_layout_and_holes(self):
        self.assertEqual(c.validated(W,[]),[])
        q=[tick(i) for i in (1439,3,0)]
        a=c.validated(W,q)
        self.assertEqual(c.validated(W,list(reversed(q))),a)
        self.assertEqual(c.tocsv(a).splitlines()[1],b'1753401600,9,12,8,11.5,4,42.4')
        self.assertEqual(len(a),3)
        with self.assertRaises(ValueError):c.tocsv(a+a)
        q[0][-2]='4e-03'
        self.assertEqual(c.validated(W,q)[-1][-2],'4e-03')
    def test_corrupt_row(self):
        for k,alts in enumerate([[True,1753401600,'1753401601','1753401599','0','9'*11],['0','7','nan','1e+1000',8],['12.1','0','-1','1_0'],['11','12,'],['0','10',' '],['0',None,'1.'+'1'*71],['1E','+1','-1',' 1','Infinity']]):
            for v in alts:
                a=tick()
                a[k]=v
                with self.subTest(k=k,v=v),self.assertRaises(ValueError):c.validated(W,[a])
        for a in [[tick(-1)],[tick(1440)],[tick()[:6]],[tick()+['1']],[tick(),tick()],[tick(2),tick(4),tick(1)],[tick()]*1501]:
            with self.assertRaises(ValueError):c.validated(W,a)
    def test_stops(self):
        for e in (Reply(429),Reply(302),Reply(451),Reply(403),Reply(401),Reply(500),Reply(mime='text/html'),
           Reply(body=b''),Reply(body=b'{'),Reply(body=b'\xff'),Reply(body=b'{"code":"200000","data":[],"data":[]}'),
           Reply(body=b'{"code":200000,"data":[]}'),Reply(body=b'{"code":"200000","data":NaN}'),
           Reply(body=b'1'*(c.SIZE+1)),Reply(extra=[('Content-Length','9000')]),Reply(extra=[('Content-Length','3')]*2),
           Reply(extra=[('Location','/')]),Reply(extra=[('Retry-After','0')]),Reply(extra=[('WWW-Authenticate','')]),
           Reply(extra=[('Content-Encoding','gzip')]),Reply(extra=[('Content-Length',str(len(msg([tick()])))),('Transfer-Encoding','chunked')])):
            r,_,rows=capture(e)
            self.assertEqual('stopped',r['state'])
            self.assertFalse(rows)
    def test_valid_and_invalid(self):
        e=Reply(extra=[('Content-Length',str(len(msg([tick()]))))])
        self.assertEqual('ok',capture(e)[0]['state'])
        self.assertEqual('ok',capture(Reply(body=msg([])))[0]['state'])
        self.assertEqual('invalid',capture(Reply(body=msg([tick(),tick()])))[0]['state'])
    def test_mock_transport(self):
        with mock.patch.object(c.http.client,'HTTPSConnection') as h:
            h.return_value.request.side_effect=TimeoutError
            self.assertEqual(c.readpage(W)[0]['error'],'transport')
    def test_replay_and_stop(self):
        with tempfile.TemporaryDirectory()as d,contextlib.redirect_stdout(io.StringIO()):
            lab=Path(d).resolve()
            here=lab/'sim'
            here.mkdir()
            for f in c.FILESET:(here/f).write_bytes(b'fixture')
            paths=['teams/'+s+'/'+str(k) for s in ('quantity_hold','income_retest')for k in (1,2)]
            for s in paths:
                (lab/s).parent.mkdir(exist_ok=True,parents=True)
                (lab/s).write_bytes(b'protocol')
            with mock.patch.object(c,'LAB',lab),mock.patch.object(c,'HERE',here),mock.patch.object(c.http.client,'HTTPSConnection') as h,mock.patch.object(c,'ms',side_effect=iter(range(c.END*1000,c.END*1000+300000,1800))):
                with self.assertRaises(ValueError):c.freeze(paths[:3])
                with self.assertRaises(ValueError):c.freeze(paths+paths)
                with self.assertRaises(ValueError):c.freeze(paths+['teams/../escape'])
                c.freeze(paths)
                pin=c.sha((here/'Freeze.json').read_bytes())
                with self.assertRaises(ValueError):c.fetch('9'*64)
                h.return_value.getresponse.side_effect=[Reply(),Reply(body=msg([tick(),tick()])),Reply(429)]
                c.fetch(pin)
                self.assertEqual(3,h.call_count)
                with self.assertRaises(ValueError):c.fetch(pin)
                self.assertEqual(3,h.call_count)
                self.assertFalse((here/'raw/ETH-0.json').exists())
                self.assertTrue((here/'raw/BTC-0.json').exists())
                blob=(here/'Manifest.json').read_bytes()
                m=c.unpack(blob)
                self.assertTrue(m['stopped'])
                self.assertEqual(m['missing']['BNB'],12503)
                self.assertEqual(m['missing']['BTC'],12504)
                mpin=c.sha(blob)
                c.review(mpin)
                for f in (here/'raw/BNB-0.json',here/'BNB.csv',here/'records/BTC-0.json',here/'tests.py',lab/paths[0],here/'Manifest.json'):
                    orig=f.read_bytes()
                    f.write_bytes(orig+b' ')
                    with self.assertRaises(ValueError):c.review(mpin)
                    f.write_bytes(orig)
                c.review(mpin)
if __name__=='__main__':unittest.main()
