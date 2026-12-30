import unittest,time
from itertools import product
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import observe_tick as o, ballot_tick as b
import timing_math as m, timing as t
sample=dict(symbol='XUSDT',base='X',team='majors',quote='USDT',bid=99,ask=99.8,at=98,decision=100,
            slot=0,yes=10,minimum=5,volume=400)

def pair(a=99.8,b=99.8,c=100,d=None):
    return m.measure(sample|dict(ask=a,minimum=d),[[165,160,b,b-1,b],[1001,1000,c,c,c+1]])

class Select(unittest.TestCase):
    def test_yes_first(self):
        self.assertEqual(m.choose([sample,sample|dict(symbol='Y',yes=11,volume=1)])[0]['symbol'],'Y')
    def test_tiebreak(self):
        self.assertEqual(m.choose([sample,sample|dict(symbol='Y',volume=401)])[0]['symbol'],'Y')
        self.assertEqual(m.choose([sample,sample|dict(symbol='A')])[0]['symbol'],'A')
    def test_duplicate(self):
        with self.assertRaises(ValueError):m.choose([sample,sample])
    def test_none(self):
        self.assertEqual(m.choose([]),[])
        self.assertIsNone(m.summary([])['difference']['mean'])
    def test_bad_inputs(self):
        for field,value in [('yes',True),('yes',13),('yes',9),('volume',0),('symbol','<a>')]:
            with self.assertRaises(ValueError):m.choose([sample|{field:value}])
class Windows(unittest.TestCase):
    def test_timestamps(self):
        for t,r,out in [(0,0,True),(0,120,True),(90,120,True),(-.001,10,False),(90.001,120,False),
                         (90,120.001,False),(20,19,False)]:
            self.assertEqual(m.mark([[r,t,2,1,3]],0,'ask')['value']==3,out)
    def test_no_substitution(self):
        d=m.mark([[24,10,4,2,5],[14,10,2,1,3],[25,14,3,1,4]],0,'bid')
        self.assertEqual(d['value'],1)
        self.assertTrue(d['subsequent_dispute'])
    def test_duplicates(self):
        a=[14,10,2,1,3];b=[18,10,2,1,3]
        self.assertFalse(m.mark([a,b],0,'bid')['subsequent_dispute'])
    def test_preconflict(self):
        d=m.mark([[14,10,2,3,2],[18,10,2,1,3]],0,'bid')
        self.assertEqual(d['status'],'conflict')
    def test_reversal(self):
        d=m.mark([[14,10,2,1,3],[18,9,2,1,3]],0,'ask')
        self.assertTrue(d['subsequent_dispute'])
    def test_spans(self):
        for av,ev in [(250,1000),(160,1090)]:
            r=m.measure(sample,[[av,av,2,1,3],[ev,ev,2,1,3]])
            self.assertEqual(r['delayed_span'],ev-av)
    def test_age(self):
        with self.assertRaises(ValueError):m.measure(sample|dict(at=-21),[])
class Arithmetic(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(m.result(99.8,100),0)
        self.assertEqual(m.result(100,100),-m.q('.2'))
    def test_transition(self):
        combinations=[pair(a,b) for a,b in product((99.7,99.8,99.9),repeat=2)]
        s=m.summary(combinations)
        self.assertEqual(set(s['matrix'].values()),{1})
        self.assertEqual(s['difference']['mean'],0)
        self.assertEqual(s['first']['ties'],3)
    def test_unknown(self):
        r=m.measure(sample,[[1000,1000,101,101,102]])
        s=m.summary([pair(),r])
        self.assertEqual(s['matched'],1)
        self.assertEqual(s['delayed_limits'],[0,1])
        self.assertEqual(s['original_limits'],[1,1])
    def test_minimum(self):
        for v,k in [(None,'unknown'),('0.82','initial_only'),('0.820001','above'),('.695606','within_stress'),('.6956061','initial_only')]:
            self.assertEqual(pair(d=v)['size'],k)
    def test_halves(self):
        s=m.report([pair()|dict(slot=17),pair(99.7,99.9)|dict(slot=18,base='Y')])
        self.assertEqual(s['halves'][0]['difference']['mean'],0)
        self.assertLess(s['excluding']['X']['mean'],0)
        self.assertEqual(s['excluding']['Y']['mean'],0)
    def test_duplicate_slot(self):
        with self.assertRaises(ValueError):m.report([pair(),pair()])
class Integration(unittest.TestCase):
    def test_whole(self):
        from test_schedule import fixture
        import json
        with TemporaryDirectory(dir=t.DIR,prefix='sim-') as td,patch.object(o,'ROOT',Path(td)),patch('ballot_tick.confirm',return_value='synthetic'),patch.object(time,'time',return_value=o.STOP+150):
            fixture(Path(td));z=b.snapshot(36)
            with patch.object(t.a,'RESULTS',Path(td)),patch.object(t.a,'read_result',return_value=(z,'fake')),patch.object(t,'check_lock'):
                t.run(36)
                payload=json.loads((Path(td)/'Timing-36.json').read_bytes())
                self.assertEqual(payload['results']['all']['matched'],36)
                self.assertEqual(payload['results']['all']['difference']['mean'],0)
                self.assertEqual(len(payload['candidates']['0']),2)
                self.assertTrue(all(x['symbol']=='BTCUSDT' for x in payload['rows']))
if __name__=='__main__':unittest.main()
