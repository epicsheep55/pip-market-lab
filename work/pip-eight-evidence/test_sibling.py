import unittest,copy
from unittest.mock import patch
import native as n
import sibling as s
import rotate as r
class AlternateMarket(unittest.TestCase):
    def test_existing_choices_unchanged(self):
        for p in s.PERIODS:
            body=n.read('rotation-'+p+'.json')
            self.assertIs(s.schedule(body,p),body['schedule'])
        self.assertEqual(r.verify()['index'],5)
    def test_no_rolled_signals(self):
        b=n.read('rotation-a.json');b['schedule'][0][0]+=300
        with self.assertRaises(ValueError):s.schedule(b,'a')
    def test_no_cross_universe(self):
        b=n.read('rotation-a.json');b['schedule'][0][1][0]='XYZ'
        with self.assertRaises(ValueError):s.schedule(b,'a')
        for v,m in [('BONK','2024-12'),('JUP','2026-12'),('JUPUSDC','2025-03')]:
            with self.assertRaises(ValueError):s.safe_pair(v,m)
    def test_separate_price_archive(self):
        root=s.spot.FOLDER;old=s.spot.SPOT
        with patch.object(s.spot,'spool',side_effect=LookupError())as obj:
            with self.assertRaises(LookupError):s.month('WIF','2026-02')
            obj.assert_called_once_with('WIFUSDT','2026-02',None)
        self.assertEqual(s.spot.FOLDER,root);self.assertEqual(s.spot.SPOT,old)
    def series(self,mode,gap=False):
        q={'SOL':{},'JUP':{t:(1.,1.,.999,1.,12000.)for t in range(n.S,n.S+n.T,n.S)if not(gap and t>2*n.S)}}
        sched=[(0,['JUP']*7,6)]
        m=r.COST[mode]
        row=r.run_book(q,sched,0,n.T+7*n.S,0,m)
        self.assertTrue(s.audit(row,m,0,n.T+7*n.S,sched,0))
        return row,m,sched
    def test_unresolved(self):
        z,m,t=self.series('primary',True)
        self.assertIsNone(z['net']);self.assertEqual(z['n'],0)
        z['net']=0
        with self.assertRaises(ValueError):s.audit(z,m,0,n.T+7*n.S,t,0)
    def test_exact_funding(self):
        for mode,deposits in [('primary',2),('direct',1)]:
            z,m,t=self.series(mode)
            self.assertEqual(z['n'],1);self.assertLess(z['net'],0)
            self.assertLess(z['stress'],z['net'])
            self.assertEqual(z['trades'][0]['hold_lamports'],r.SPL*deposits)
            for field in ('raw','paid','return_raw','gas','cash','hold_lamports'):
                y=copy.deepcopy(z);y['trades'][0][field]+=1
                with self.assertRaises(ValueError):s.audit(y,m,0,n.T+7*n.S,t,0)
if __name__=='__main__':unittest.main()

