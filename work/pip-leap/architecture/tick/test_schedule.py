"""End-to-end case for schedule boundaries and cross-window continuity. No app IO."""
from test_ballot import *
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import observe_tick as o
def fixture(directory):
    for t,k,i in grid():
        if k=='local':
            data=dict(at=t,cycle=i+1,faults=0,rows=[[a,'majors',t-2,100.,99.98,100.02]for a in ('BTCUSDT','ETHUSDT')])
        elif k=='info':
            data=dict(rows={'ETHUSDT':META,'BTCUSDT':dict(META,market=['BTC','USDT',5.0])},ambiguous=0)
        else:
            data=dict(rows=[dict(ROW,closeTime=(t-1)*1000,symbol=a)for a in ('BTCUSDT','ETHUSDT')])
        x=dict(t=t,kind=k,n=i,lock=LOCK,began=t+.05,received=t+1,sent=t+.1,status='ready',data=data)
        record(name(k,i),o.encode(x))
class EndToEnd(unittest.TestCase):
    def test_grid(self):
        with TemporaryDirectory(dir=DIR,prefix='synthetic-')as tmp,patch.object(o,'ROOT',Path(tmp)),patch('ballot_tick.confirm',return_value='synthetic'),patch.object(time,'time',return_value=o.STOP+150):
            fixture(Path(tmp))
            prev=[]
            for n in (1,6,18,36):
                z=snapshot(n);check(prev==z['rows'][:len(prev)])
                prev=z['rows']
                self.assertEqual(len(prev),n*2)
                for x in prev:
                    self.assertTrue(x['eligible'] and x['passed'] and x['later'])
                    self.assertEqual(x['case']['last']['down'],[8])
                    self.assertEqual(x['case']['linked']['down'],[7])
                self.assertEqual(z['receipts']['tick-ready'],n)
                self.assertEqual(z['receipts']['info-ready'],(n+2)//3)
            self.assertEqual(len(z['source']),790)
            self.assertTrue(all(len(s[1])==64 for s in z['source']))
if __name__=='__main__':unittest.main(defaultTest='EndToEnd')
