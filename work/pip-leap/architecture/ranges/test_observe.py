"""Offline collector guards, no internet or user identifiers."""
from pathlib import Path
from unittest import TestCase,main,mock
from tempfile import TemporaryDirectory
import observe as obs
import json
SAMPLE='1a'
DUE=1798391280
class Local:
    def __init__(self,code,payload=b''):
        self.status_code=code;self.data=payload;self.n=0
    def stream(self,method,url,json):
        if not (method=='POST'and url==obs.prior.URL and json=={'stub':1}):raise AssertionError()
        self.n+=1
        return self
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def iter_bytes(self,chunk):
        yield self.data

class Tests(TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p=mock.patch.object(obs,'OUT',Path(t.name).resolve())
        p.start()
        self.addCleanup(p.stop)
    def test_clock(self):
        for j in (-1,-0.5,90,180):self.assertFalse(obs.in_time(DUE+j,DUE))
        for j in (0,1,89,89.999):self.assertTrue(obs.in_time(DUE+j,DUE))
        self.assertEqual(obs.verified()[SAMPLE],DUE)
    def test_one_request(self):
        for j,code in enumerate([401,403,418,429,451,503,301]):
            fake=Local(code)
            with mock.patch.object(obs.time,'time',return_value=DUE+1):
                res=obs.pull(fake,str(j),DUE,{'stub':1})
            self.assertTrue(res['stop'])
            self.assertEqual(fake.n,1)
            self.assertEqual(res['status'],'http '+str(code))
    def test_rpc_or_parse_failure(self):
        for j,payload in enumerate([b'!',b'{"jsonrpc":"2.0","id":7,"error":{"code":429}}',b'H'*1350001]):
            fake=Local(200,payload)
            with mock.patch.object(obs.time,'time',return_value=DUE+5):
                r=obs.pull(fake,'rpc'+str(j),DUE,{'stub':1})
            self.assertTrue(r['stop'])
            self.assertEqual(fake.n,1)
            self.assertEqual((obs.OUT/r['file']).read_bytes(),b'')
    def test_fresh(self):
        for j,(lag,offset,expected)in enumerate([(0,3,'ok'),(-2,4,'ok'),(60,40,'ok'),(61,2,'clock lag'),(-3,6,'clock lag'),(2,92,'late')]):
            with mock.patch.object(obs.time,'time',side_effect=[DUE+1,DUE+1,DUE+offset]),mock.patch.object(
                  obs,'decode',return_value=('ok',False,DUE+offset-lag,111)):
                r=obs.pull(Local(200,b'fake'),str(j),DUE,{'stub':1})
            self.assertEqual(r['status'],expected)
            self.assertEqual((obs.OUT/r['file']).read_bytes(),b'fake' if expected=='ok' else b'')
    def test_never_retry(self):
        meta=({'1a':DUE,'1b':DUE+1020},{'request':{},'blocked':False})
        with mock.patch.object(obs,'check',return_value=meta),mock.patch.object(obs.time,'time',return_value=DUE+1),mock.patch.object(
                obs.httpx,'Client',side_effect=AssertionError()):
            with mock.patch('builtins.print'):obs.collect('abc','1a','skip')
            data=obs.receipt('1a',DUE,'abc',{})
            self.assertEqual(data['reason'],'scanner unavailable')
            with self.assertRaises(ValueError):obs.collect('abc','1a','watch')
            with self.assertRaises(ValueError):obs.collect('abc','1b','watch')
            self.assertFalse((obs.OUT/'1b.start').exists())
    def test_preceding_interruption(self):
        meta=({'1a':DUE,'1b':DUE+1020},{'request':{},'blocked':False})
        (obs.OUT/'1a.start').write_bytes(b'{}')
        with mock.patch.object(obs,'check',return_value=meta),mock.patch.object(obs.time,'time',return_value=DUE+1022),mock.patch.object(
                obs.httpx,'Client',side_effect=AssertionError()):
            with mock.patch('builtins.print'):obs.collect('abc','1b','watch')
            self.assertEqual(obs.receipt('1b',DUE+1020,'abc',{})['reason'],'earlier refusal')
    def test_inconsistent_stop(self):
        fake=Local(429)
        prefix=dict(key='1a',at=DUE,lock='pin')
        with mock.patch.object(obs.time,'time',return_value=DUE+5):
            task=obs.pull(fake,'1a',DUE,{'stub':1})
        path=obs.OUT/'1a.json'
        (obs.OUT/'1a.start').write_bytes(obs.value(prefix))
        path.write_bytes(obs.value(prefix|dict(reason=None,task=task)))
        rec=obs.receipt('1a',DUE,'pin',{})
        self.assertTrue(rec['task']['stop'])
        task.update(stop=False)
        path.write_bytes(obs.value(prefix|dict(reason=None,task=task)))
        with self.assertRaisesRegex(ValueError,'inconsistent stop'):obs.receipt('1a',DUE,'pin',{})
        task.update(status='late')
        path.write_bytes(obs.value(prefix|dict(reason=None,task=task)))
        with self.assertRaisesRegex(ValueError,'early late'):obs.receipt('1a',DUE,'pin',{})
    def test_order(self):
        slots={'1b':DUE+1020,'1a':DUE}
        req={'request':{},'blocked':False}
        for k,t in slots.items():
            lead=dict(key=k,at=t,lock='pin')
            (obs.OUT/(k+'.start')).write_bytes(obs.value(lead))
            with mock.patch.object(obs.time,'time',return_value=t+1):
                task=obs.pull(Local(429),k,t,{'stub':1})
            (obs.OUT/(k+'.json')).write_bytes(obs.value(lead|dict(task=task,reason=None)))
        self.assertTrue(obs.history_before(slots,req,DUE+1020,'pin'))
        with self.assertRaisesRegex(ValueError,'read after stop'):
            obs.history_before(slots,req,DUE+1110,'pin')
    def test_origins(self):
        s,b,c,q=obs.prior.catalog()
        inputs=[]
        for j in ('2a','2b','3a'):
            row=obs.prior.normalized(j)
            inputs.append((j,row))
        info,req=obs.select(s,b,q,inputs)
        self.assertEqual(len(req['params'][0]),51)
        self.assertEqual(req['params'][0][:30],q['params'][0])
        self.assertEqual(info['PYTH-USDC']['origin'],'access')
        self.assertEqual(info['JUP-USDC']['origin'],'3a')
        raw=obs.safe(obs.prior.RANGE/'3a-market.raw')
        self.assertEqual(obs.decode(raw,q)[2:],(row['clock'],row['bank']))
        with self.assertRaises(ValueError):obs.decode(raw,req)
if __name__=='__main__':main()
