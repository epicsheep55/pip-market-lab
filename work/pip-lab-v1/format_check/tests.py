"""Network forbidden. Rehearse with entirely invented HTTP-shaped answers."""
from pathlib import Path
from email.message import Message
from email.utils import formatdate
import sys,unittest,socket,json
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import diagnostic as d
def no_external(event,args):
    if event.startswith('socket.'):raise AssertionError('no sockets')
sys.addaudithook(no_external)
visit,contract=d.bind()
from test_contract import sample
from contextlib import nullcontext
def response(mode):
    r=sample('JUP')
    if mode=='leg_fields':r['data']['routePlan'][0]['extraneous']=0
    if mode=='summary_fields':r['data']['extraneous']=0
    if mode=='envelope':r['extraneous']=0
    if mode=='object':r=[]
    if mode=='impact':r['data']['priceImpactPct']=2
    if mode=='denied':r={'success':False,'error':'403 denied'}
    if mode=='body_size':return b'0'*(contract.MAXLEN+1)
    if mode=='json':return b'Not a JSON object'
    return json.dumps(r).encode()
class Fake:
    def __init__(self,mode):
        self.mode=mode;self.status=200;self.n=0;self.closed=0;self.gets=0
        self.headers=Message()
        self.headers['Content-Type']='application/json'
        self.headers['Date']=formatdate(usegmt=True)
        if mode=='encoding':self.headers['Content-Encoding']='test'
    def request(self,method,path,**unused):
        if method!='GET':raise AssertionError('GET')
        self.n+=1
    def getresponse(self):
        if self.mode=='error':raise OSError()
        return self
    def getheader(self,k):return self.headers.get(k)
    def read(self,n):
        self.gets+=1
        return response(self.mode)[:n]
    def close(self):self.closed+=1
def exercise(modes,monitor):
    q=[];out=[]
    with d.record_lines(visit,contract)if monitor else nullcontext([])as q:
        for n,mode in enumerate(modes):
            rep=Fake(mode)
            with patch.object(visit.http.client,'HTTPSConnection',return_value=rep)as mocked:
                try:
                    ret=visit.request('JUP',False,620000,visit.now())
                    v=('ok',ret['expected'],ret['minimum'],ret['path'])
                except contract.Invalid as ex:v=(str(ex),)
                except OSError:v=('transport',)
            if mocked.call_count!=1 or rep.n!=1 or rep.closed!=1:raise AssertionError('activity')
            out.append(v)
    return q,out
class Audit(unittest.TestCase):
    def test_equivalence(self):
        stages=list(d.watch.values())
        cases=['ok',*stages,'denied','impact','error','ok']
        _,a=exercise(cases,False)
        q,b=exercise(cases,True)
        self.assertEqual(a,b)
        self.assertEqual([x[0] for x in b],['ok',*['shape']*7,'denied','impact','transport','ok'])
        self.assertEqual(q[1:8],stages)
        history=dict(quotes={str(i):{'sent':999+i*1300,'status':b[i][0]} for i in reversed(range(len(b)))})
        self.assertEqual(d.extract(history,q),dict(available=True,format_count=7,stages={s:1 for s in stages}))
        self.assertFalse(d.extract(history,q[1:])['available'])
        self.assertIsNone(sys.monitoring.get_tool(3))
    def test_no_attribution(self):
        fake={'quotes':{'X':{'status':'shape','sent':42},'Y':{'status':'ok','sent':42}}}
        self.assertFalse(d.extract(fake,['other','other'])['available'])
        self.assertFalse(d.extract(fake,['unknown','other'])['available'])
        fake['quotes']['Y'].pop('sent')
        self.assertEqual(d.extract(fake,['other'])['stages'],{'other':1})
    def test_stops(self):
        self.assertIsNone(sys.monitoring.get_tool(3))
        with self.assertRaises(RuntimeError):
            with d.record_lines(visit,contract)as q:raise RuntimeError()
        self.assertIsNone(sys.monitoring.get_tool(3))
        self.assertEqual(q,[])
        with d.record_lines(visit,contract):
            with self.assertRaises(ValueError):
                with d.record_lines(visit,contract):pass
        self.assertIsNone(sys.monitoring.get_tool(3))
    def test_repeated(self):
        m=['leg_fields','summary_fields']*14
        q,b=exercise(m,True)
        self.assertEqual(q,m)
        self.assertEqual(len(q),28)
        self.assertTrue(all(x[0]=='shape'for x in b))
    def test_no_admission(self):
        for bad in ['0015','0115','2215','0240','-115','1215 ','5215','2115a',1,False,'↕']:
            self.assertRaises(ValueError,d.validate,bad)
    def test_unrelated(self):
        a=d.fingerprint()
        with d.record_lines(visit,contract) as q:
            assert sum(i*i for i in range(256))>100
            self.assertEqual(a,d.fingerprint())
        self.assertEqual(q,[])
    def test_denial_stops(self):
        def go(active):
            now=contract.tick(0)+3000
            r=Fake('denied')
            with (d.record_lines(visit,contract)if active else nullcontext([]))as q:
                with patch.object(visit.http.client,'HTTPSConnection',return_value=r),patch.object(visit,'now',return_value=now):
                    a=visit.visit(0,[],'f'*64,visit.request,lambda:now,lambda _:None)
            self.assertEqual((r.n,r.gets,r.closed),(1,1,1))
            self.assertTrue(a['halted'])
            self.assertEqual(len(q),int(active))
            return a
        self.assertEqual(go(True),go(False))
if __name__=='__main__':unittest.main()
