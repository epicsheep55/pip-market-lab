"""Synthetic controls for PIP-95, with no external connections, existing prices or mutations."""
import collections,csv,io,json,sys,tempfile,time,unittest,zipfile
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
import httpx
from pathlib import Path
import sys
if not (sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__):raise SystemExit('Use Python 3.12 -I -B')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect as c
import matrix as m

PAIR='JUPUSDT'
YM='2025-01'
NAME=m.label(PAIR,YM)
def row(month=YM,k=0):
    t=int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())+3600*k
    u=1000000 if month >= '2025-01' else 1000
    return [str(t*u),'1.00000000','1.10','.90'.replace('.','0.'),'1.01','1000',str((t+3600)*u-1),'1000','19','500','500','0']
def bundle(month=YM,rows=None,fn=None,extra=False):
    stream=io.BytesIO()
    member=fn or m.label(PAIR,month)[:-4]+'.csv'
    content=io.StringIO(newline='')
    csv.writer(content).writerows(rows if rows is not None else [row(month)])
    with zipfile.ZipFile(stream,'w') as z:
        z.writestr(member,content.getvalue().encode('ascii'))
        if extra:z.writestr('second','x')
    a=stream.getvalue()
    return a,(m.sha(a)+'  '+m.label(PAIR,month)+'\n').encode()
def edited(i,delta=0,k=0,v=None):
    r=row(k=k)
    r[i]=str(int(r[i])+delta) if v is None else str(v)
    return r
def readbars(rows):
    return m.decode(PAIR,YM,*bundle(rows=rows))
class Bars(unittest.TestCase):
    def test_period_and_membership(self):
        self.assertEqual(m.DATES[0],'2024-03')
        self.assertEqual(m.DATES[-1],'2026-11')
        self.assertEqual(len(m.DATES)*len(set(m.PAIRS)),99)
        self.assertNotIn('ZECUSDT',m.PAIRS)
        self.assertEqual(m.bounds('2024-02')[1]-m.bounds('2024-02')[0],29*86400)
        self.assertEqual(m.bounds('2024-12')[1],m.bounds(YM)[0])
        for mm in ('2024-03','2024-12',YM,'2026-11'):
            prices,receipt=m.decode(PAIR,mm,*bundle(mm))
            self.assertEqual(len(prices),1)
            self.assertEqual(prices[0][1],m.bounds(mm)[0])
            self.assertEqual(receipt['missing'],receipt['expected']-1)
    def test_tiny(self):
        r=row()
        r[1:5]=['0.000000000000000000000001']*4
        r[7]='0.000000000000000000001'
        r[10]='0.0000000000000000000005'
        self.assertRaises(ValueError,readbars,[r])
        r=row()
        r[1]='1.000000000'
        self.assertRaises(ValueError,readbars,[r])
        self.assertEqual(readbars([row()])[0][0][2],'1.00000000')
    def test_dates(self):
        self.assertEqual(m.PAIRS,['JUPUSDT','PYTHUSDT','RAYUSDT'])
        self.assertEqual(sum((m.bounds(k)[1]-m.bounds(k)[0])//3600 for k in m.DATES),24120)
        self.assertRaises(ValueError,m.label,PAIR,'2024-02')
        self.assertRaises(ValueError,m.label,PAIR,'2026-12')
    def test_finite(self):
        for v in ['','x','nan','Inf','-0','1.','1e3','10,000','1.0.2','1.'+'0'*25]:
            self.assertRaises(ValueError,readbars,[edited(3,v=v)])
    def test_turnover(self):
        for i,v,why in [(1,'2','price'),(3,'0','price'),(8,'0','inactive'),(10,'0','takers'),(9,'1001','takers'),(7,'899.0999','turnover'),(10,'550.5501','taker_turnover')]:
            self.assertEqual(m.admissible(edited(i,v=v)),why)
        for i,v in [(7,'899.1'),(10,'550.55')]:
            self.assertEqual(m.admissible(edited(i,v=v)),'ok')
    def test_both_overlap(self):
        self.assertRaises(ValueError,readbars,[row(),edited(0,-1,1),row(k=2)])
        early=edited(0,-1,1)
        early[6]=str(int(early[6])-1)
        out,d=readbars([row(),early,row(k=2)])
        self.assertEqual(d['discarded'],{'overlap':2})
        self.assertEqual(len(out),1)
    def test_gap_and_partial(self):
        out,d=readbars([edited(6,-1),edited(0,1,2),row(k=3)])
        self.assertEqual(d['discarded'],{'off_hour':1,'truncated':1})
        self.assertEqual(d['missing'],743)
        self.assertEqual(len(out),1)
    def test_bounds(self):
        for group in [[row(),row()],[row(k=1),row()],[row(k=-1)],[row(k=744)],[],[row()[:11]],[edited(6,1)],[edited(8,v='4.2')],[edited(6,v=2)]]:
            self.assertRaises(ValueError,readbars,group)
    def test_wrong_unit(self):
        r=row()
        for i in (0,6):r[i]=str(int(r[i])//1000)
        self.assertRaises(ValueError,readbars,[r])
    def test_archive(self):
        for args in [{'extra':True},{'fn':'../file.csv'},{'fn':'second.csv'}]:
            self.assertRaises(ValueError,m.decode,PAIR,YM,*bundle(**args))
    def test_checksum(self):
        a,b=bundle()
        for x,y in [(a+b'\n',b),(a,b+b'...'),(a,b.replace(b'JUP',b'ABC')),(a,b'!'),(b'a'*250001,b)]:
            self.assertRaises(ValueError,m.decode,PAIR,YM,x,y)
        self.assertRaises(ValueError,m.label,'../',YM)
        self.assertRaises(ValueError,m.label,PAIR,'2024-13')
    def test_gap_visible(self):
        bars,summary=readbars([row(),row(k=4)])
        self.assertEqual([t[1]for t in bars],[m.bounds(YM)[0],m.bounds(YM)[0]+14400])
        self.assertEqual(summary['missing'],742)
class Clock:
    def __init__(self):self.t=0
    def monotonic(self):return self.t
    def sleep(self,n):self.t+=n
    def time_ns(self):return round(self.t*1e9)

class Read(unittest.TestCase):
    def setUp(self):
        self.body,self.proof=bundle()
        self.queue=[]
        self.requests=[]
        self.client=httpx.Client(transport=httpx.MockTransport(self.reply),trust_env=False,follow_redirects=False)
        self.addCleanup(self.client.close)
        self.reader=c.Reader(self.client)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name).resolve()
        self.folder=root/'cache'
        self.folder.mkdir()
        self.old=root/'plain'
        self.old.mkdir()
        for mod in (c,m):
            self.enterContext(patch.multiple(mod,ROOT=root,HERE=root,CACHE=self.folder,OLD={'synthetic':self.old}))
        self.enterContext(patch.object(c,'time',Clock()))
    def reply(self,request):
        self.assertEqual(request.method,'GET')
        self.assertEqual(request.url.host,'data.binance.vision')
        self.assertNotIn('authorization',request.headers)
        self.assertNotIn('cookie',request.headers)
        self.requests.append(str(request.url))
        r=self.queue.pop(0)
        if isinstance(r,Exception):raise r
        if isinstance(r,tuple):return httpx.Response(200,content=r[0],headers=r[1])
        if isinstance(r,bytes):return httpx.Response(200,content=r)
        return httpx.Response(r)
    def pair(self,found=None):
        return self.reader.get_pair(PAIR,YM,{'found':found or {}})
    def test_absent_checksum(self):
        self.queue=[404]
        self.assertEqual(self.pair()['missing'],'checksum')
        self.assertEqual(len(self.requests),1)
    def test_absent_zip(self):
        self.queue=[self.proof,404]
        self.assertEqual(self.pair()['missing'],'archive')
        self.assertEqual(len(self.requests),2)
    def test_ok_repeat(self):
        self.queue=[self.proof,self.body]
        obj=self.pair()
        self.assertEqual(m.sources(obj)[0][0],PAIR)
        self.assertEqual(self.reader.trail[1]['gap_us'],1680000)
        self.assertRaises(ValueError,self.pair)
        self.assertEqual(len(self.requests),2)
        self.assertRaises(ValueError,m.once,self.folder/NAME,b'new bytes')
        self.assertEqual((self.folder/NAME).read_bytes(),self.body)
    def test_denied(self):
        self.queue=[429,401,403,418,301]
        for _ in range(5):self.assertRaises(c.ProviderStop,self.pair)
        self.assertEqual([r['attempt']for r in self.reader.trail],[1]*5)
    def test_headers(self):
        for item in [(b'a',{'Content-Length':'257'}),(b'a',{'Content-Length':'2'}),(b'bad',{}),b'A'*257,b'a'*64+b'  not-mine.zip']:
            self.queue=[item]
            self.assertRaises(ValueError,self.pair)
        self.assertEqual(len(self.requests),5)
    def test_retry(self):
        self.queue=[httpx.ReadTimeout('wait'),503,self.proof,self.body]
        self.assertEqual(self.pair()['status'],'verified')
        self.assertEqual([r['gap_us']for r in self.reader.trail],[None,3000000,6000000,1680000])
    def test_stop(self):
        self.queue=[httpx.ConnectError('offline')]*4
        self.assertRaises(c.ProviderStop,self.pair)
        self.assertEqual(len(self.requests),3)
    def test_corruption(self):
        self.queue=[self.proof,self.body+b' ']
        self.assertRaises(ValueError,self.pair)
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_old(self):
        (self.old/NAME).write_bytes(self.body)
        checksum=self.old/(NAME+'.CHECKSUM')
        checksum.write_bytes(self.proof)
        seen=m.inventories()
        self.assertEqual(len(seen),1)
        obj=self.pair(seen)
        self.assertEqual(m.sources(obj)[0][0],PAIR)
        self.assertEqual(len(self.requests),0)
        checksum.write_bytes(b'!')
        self.assertRaises(ValueError,m.inventories)
        self.assertRaises(ValueError,m.sources,obj)
    def test_freeze_fail(self):
        self.assertRaises(ValueError,m.read,self.old.parent.parent/'no.txt')
        self.assertRaises(ValueError,m.once,self.old/'broken',b'x')
if __name__=='__main__':unittest.main()
