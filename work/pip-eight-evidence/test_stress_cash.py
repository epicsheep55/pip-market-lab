import unittest
import native as n
import rotate as r
import stress_cash as sc
class BudgetReplay(unittest.TestCase):
    def test_shrinks(self):
        times=[0,n.T+n.D];name='JUP';end=times[-1]+n.T+7*n.S
        sched=[(t,[name]*7,6)for t in times]
        quote={'SOL':{},name:{t:(1.,1.,1.,1.,12500.)for t in range(n.S,end,n.S)}}
        row=r.run_book(quote,sched,0,end,0,r.BASE)
        a=sc.wallet(quote,row,0,end,'primary',0);b=sc.wallet(quote,row,0,end,'primary',1)
        self.assertEqual(a['n'],2);self.assertEqual(b['n'],2)
        self.assertAlmostEqual(row['net'],a['net']);self.assertEqual(b['resized'],1)
        self.assertLess(b['closed'][1]['u'],a['closed'][1]['u']);self.assertLess(b['net'],a['net'])
        self.assertEqual(b['gas'],a['gas']);self.assertEqual(b['closed'][1]['rent'],0)
        self.assertEqual(b['closed'][0]['back'],a['closed'][0]['back']*99//100)
        row['trades'][0]['gas']-=1
        with self.assertRaises(ValueError):sc.wallet(quote,row,0,end,'primary',0)
    def test_unresolved(self):
        quote={'SOL':{},'BONK':{n.S:(1.,1.,1.,1.,12500.)}}
        row=r.run_book(quote,[(0,['BONK']*7,6)],0,n.T+7*n.S,0,r.BASE)
        for j in (0,1):
            v=sc.wallet(quote,row,0,n.T+7*n.S,'primary',j)
            self.assertIsNone(v['net']);self.assertEqual(v['pending']['k'],'BONK')
    def test_no_invented_fills(self):
        q={'SOL':{}}
        a=sc.wallet(q,{'trades':[],'incomplete':None},0,n.T+7*n.S,'primary',1)
        self.assertEqual(a['n'],0);self.assertEqual(a['gas'],10000000)
        self.assertAlmostEqual(a['cash']/n.U,7.3871);self.assertEqual(a['net'],0)
if __name__=='__main__':unittest.main()

