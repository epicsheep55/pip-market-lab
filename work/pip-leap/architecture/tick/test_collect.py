"""Synthetic credentials-free collection checks. Local and remote inputs are stubbed."""
import unittest,tempfile
from unittest.mock import patch
from pathlib import Path
import observe_tick as m
D=Path(__file__).resolve().parent
X='ab'*32
r={'symbol':'ETHUSDT','base':'ETH','quote':'USDT','price':42.,'ask':43.,'bid':40.,'at':54.,'team':'majors'}
def pair():
    return {'cycle':4,'as_of':55.,'faults':0,'teams':[dict(key='majors',tracking=False,faults=0,rows=[r])]}
def info():
    return {'symbols':[dict(symbol='ETHUSDT',baseAsset='ETH',quoteAsset='USDT',status='TRADING',isSpotTradingAllowed=True,
         filters=[dict(filterType='PRICE_FILTER',minPrice='0.01',maxPrice='5',tickSize='0.01'),dict(filterType='MIN_NOTIONAL',minNotional='5')])]}
class Observe(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory(dir=D,prefix='coll-test-');self.addCleanup(self.dir.cleanup)
        for module,name,target in [(m,'ROOT',Path(self.dir.name)),(m,'live_ok',lambda now:True),(m,'seal',lambda:X),
          (m,'meta_for',lambda i,lock:True),(m.local,'readlocal',lambda:(57.5,57.5,pair())),(m.time,'time',lambda:57.5)]:
            ch=patch.object(module,name,target);ch.start();self.addCleanup(ch.stop)
        f=patch.object(m.spot,'_download',return_value=[dict(symbol='ETHUSDT',other='unused',count=55)])
        self.fn=f.start();self.addCleanup(f.stop)
    def test_schedule(self):
        a=m.grid()
        self.assertEqual(len(set(t for t,k,i in a)),790)
        self.assertEqual(m.stamp(a[0][0]),'2026-12-26T22:02:10+00:00')
        self.assertEqual(m.stamp(a[-1][0]),'2026-12-27T10:23:10+00:00')
        self.assertEqual(m.stamp(max(t for t,k,i in a if k=='tick')),'2026-12-27T10:04:35+00:00')
        self.assertEqual([sum(1 for _,x,_ in a if x==k)for k in ['local','tick','info']],[742,36,12])
    def save(self,k,flag='ready'):
        v=m.observe(55,k,0,X,False)
        self.assertEqual(v['status'],flag)
        m.record(m.name(k,0),m.encode(v));self.assertEqual(m.load_sample(55,k,0,X),v)
        return v
    def test_local(self):
        v=self.save('local');self.fn.assert_not_called()
        self.assertEqual(v['data']['rows'],[['ETHUSDT','majors',54,42,40,43]])
    def test_dup(self):
        p=pair();p['teams'][0]['rows']*=2
        with self.assertRaises(ValueError):m.local_rows(p)
    def test_bad_row(self):
        p=pair();p['teams'][0]['rows']=[dict(r,team='gaming')]
        with self.assertRaises(ValueError):m.local_rows(p)
    def test_one_remote(self):
        v=self.save('tick')
        self.assertEqual(set(v['data']['rows'][0]),set(m.FIELDS))
        self.assertEqual(m.observe(55,'tick',0,X,False)['status'],'already_attempted')
        self.fn.assert_called_once_with(m.spot._TICKERS,m.spot._TICKER_LIMIT,57.5)
        with self.assertRaises(FileExistsError):m.record(m.name('tick',0),m.encode(v))
        with self.assertRaises(ValueError):m.load_sample(55,'tick',0,X+'a')
    def test_remote_info(self):
        self.fn.return_value=info()
        v=self.save('info')
        self.assertEqual(v['data']['rows']['ETHUSDT']['market'],['ETH','USDT',5])
        self.assertEqual(v['data']['rows']['ETHUSDT']['grid']['tickSize'],'0.01')
        self.fn.assert_called_once_with(m.spot._INFO,m.spot._INFO_LIMIT,57.5)
    def test_repeat_info(self):
        t=info();t['symbols']*=2
        with self.assertRaises(ValueError):m.info_rows(t)
    def test_grid_duplicate(self):
        t=info();t['symbols'][0]['filters']*=2
        self.assertIsNone(m.info_rows(t)['rows']['ETHUSDT']['grid'])
    def test_missing(self):
        with patch.object(m,'meta_for',return_value=False):self.save('tick','missing_metadata')
        self.fn.assert_not_called()
    def test_stop(self):
        self.assertEqual(m.observe(55,'tick',1,X,True)['status'],'stopped')
        self.fn.assert_not_called()
    def test_restricted(self):
        self.fn.side_effect=m.spot.PublicError('Public spot feed returned HTTP 429',200)
        self.assertEqual(self.save('tick','http_block')['code'],429)
    def test_idle(self):
        with patch.object(m,'live_ok',return_value=False):
            for k in ['tick','info','local']:self.save(k,'not_idle')
        self.fn.assert_not_called()
    def test_late(self):
        self.assertEqual(m.observe(0,'tick',0,X,False)['status'],'late')
        self.fn.assert_not_called()
    def test_failure(self):
        self.fn.side_effect=m.httpx.ReadTimeout('testing')
        self.assertEqual(self.save('tick','unavailable')['error'],'ReadTimeout')
    def test_wrong_folder(self):
        for k,i in [('invalid',1),('info',1000),('local',-1)]:
            with self.assertRaises(ValueError):m.name(k,i)
if __name__=='__main__':unittest.main()
