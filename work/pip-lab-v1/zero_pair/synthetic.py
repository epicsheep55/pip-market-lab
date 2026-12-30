"""Rehearse sample boundaries. Synthetic values only, no archive required."""
from pathlib import Path
from hashlib import sha256
from dataclasses import replace
import sys,json,unittest
HERE=Path(__file__).resolve().parent
assert __debug__ and sha256((HERE/'check_pairs.py').read_bytes()).hexdigest()=='fd73818ee68cfb38de2e3af64c74c3fd033bf24632f2b2d5ca04da0c4dc13635'
sys.path.insert(0,str(HERE))
from check_pairs import STOP,Seen,Observe,compare,stats

def event(ordinal,ts=0,side='buy',rate=0,**options):
    r=Seen((ordinal,0),ts,'none',(ordinal-1,ordinal-1),(ordinal,ordinal),(0,0,0,rate),side)
    return replace(r,**options)

def group(*rows):
    data=Observe()
    for r in rows:
        data.add('sample',r,9000000,0 if sum(r.rates)==0 else 4500,r.side,True,False)
    return data.summary()

class Controls(unittest.TestCase):
    def test_boundaries(self):
        x=stats([1,999,1000,99999,100000,3999999,4000000,4000001])
        self.assertEqual(x['bands'],[2]*4)
        self.assertEqual(x['median'],99999)
        self.assertEqual(stats([]),dict(n=0,bands=[0,0,0,0],minimum=None,maximum=None,median=None))
    def test_order_in_transaction(self):
        for a,b,want in [(1,0,0),(1,1,0),(2,1,1)]:
            x=group(event(1,1),event(a,b+1,'sell'))
            self.assertEqual(x['pools']['ordered'],want)
        x=group(event(1,1),event(2,1,'sell'))
        self.assertEqual(x['pools']['ordered'],0)
    def test_gate_precedence(self):
        row=event(1)
        self.assertEqual(compare(None,row),'no_predecessor')
        self.assertEqual(compare(row,replace(row,tag='formula')),'same_transaction')
        self.assertEqual(compare(row,event(3,tag='formula',rate=15)),'event_exception')
        self.assertEqual(compare(row,event(3,rate=15)),'reserve_change')
        self.assertEqual(compare(row,event(2,rate=15)),'rate_change')
        self.assertEqual(compare(row,event(2)),'usable')
    def test_exact_seconds(self):
        for delay in range(898,962):
            x=group(event(1,10,'sell'),event(2,11),event(3,11+delay,'sell'))
            self.assertEqual(x['follow']['seen'],int(900<=delay<960))
            self.assertEqual(x['follow']['both_usable_zero_sell'],int(900<=delay<960))
            self.assertEqual(x['follow']['missing'],int(delay<900 or delay>=960))
        for t,expected in [(STOP-961,0),(STOP-960,0),(STOP-959,1)]:
            self.assertEqual(group(event(1,t))['follow']['outside'],expected)
    def test_failed_first_is_not_replaced(self):
        x=group(event(1,0,'sell'),event(2,5),event(3,11),event(4,905,'sell',0,tag='multi'),
          event(5,915,'sell'),event(6,916,'sell'))
        self.assertEqual(x['follow']['seen'],1)
        self.assertEqual(x['follow']['both_usable_zero'],0)
        self.assertEqual(x['later'],{'event_exception|exception|zero|sell':1})
        self.assertEqual(group(event(1,5),event(2,911,'sell'))['follow']['both_usable_zero'],0)
    def test_either_side(self):
        x=group(event(1,10,'sell'),event(2,11),event(3,911),event(4,912,'sell'))
        self.assertEqual(x['follow']['both_usable_zero_sell'],0)
        self.assertEqual(x['follow']['both_usable_zero'],1)
        y=group(event(1,10,'sell'),event(2,11),event(3,911,'sell',30),event(4,912,'sell'))
        self.assertEqual(y['later'],{'rate_change|eligible|nonzero|sell':1})
        self.assertEqual(y['pools']['with_nonzero'],1)

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Controls))
    assert result.wasSuccessful()
    receipt={'groups':result.testsRun,'times_checked':64,'files':{s:sha256((HERE/s).read_bytes()).hexdigest()
             for s in ('check_pairs.py','Plan.md','synthetic.py')}}
    dst=HERE/'Controls.json'
    b=(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode()
    if not dst.exists():
        with dst.open('xb')as f:f.write(b)
    assert dst.read_bytes()==b
    print(sha256(b).hexdigest())
