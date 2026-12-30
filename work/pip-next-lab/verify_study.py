"""Independent limits, timing, archive and aggregation checks."""
import unittest
from study import *
from agents.strength import qualified
from core.voting_engine import tally
from core.pipeline import chart_blocks_entry
from chart_replay import BOOK
class TestResearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows,cls.meta,cls.anchors=data()
        cls.audit=json.loads((root/'audit.json').read_text('utf8'))
    def test_coverage(self):
        z=json.loads((root/'chart_replay.json').read_text('utf8'))
        r=z['total']
        for k,v in r.items():
            self.assertEqual(v,sum(b[k]for b in z['utc_split_0800']))
        self.assertEqual(r['chart_failed'],r['defer']+r['ambiguous_start'])
        self.assertEqual(r['approved'],self.meta['approvals'])
        self.assertEqual(len(z['retained']),7)
        self.assertEqual(len(self.rows),self.meta['count'])
        self.assertEqual(sum(x['entered'] for x in self.rows),0)
        for a,p in self.anchors:
            self.assertTrue(qualified(tally(a['votes'])))
            self.assertFalse(chart_blocks_entry(Candidate(**a['evidence']),BOOK))
    def test_bar_cutoff_and_training_disjoint(self):
        q={u:(10.,12.,9.,11.)for u in range(0,200*S,S)}
        for t in (80*S,80*S+299):
            old=series(q,t)
            self.assertEqual(len(old),20)
            for x in range(80*S,130*S,S):q[x]=(10,1000,1,20)
            self.assertEqual(old,series(q,t))
            self.assertTrue(all(len(r)==3 for r in old))
    def test_stop_and_missing(self):
        a,_=self.anchors[0];c=Candidate(**a['evidence']);p=Plan(**a['plan'])
        q={u:(1.,1.,1.,1.)for u in range(0,7*S,S)}
        normal=change(c,p,q,2*S+150)
        self.assertEqual(normal['open'],3*S)
        debit,net,_=quoted_costs(c,p)
        self.assertAlmostEqual(normal['net'],float((net-debit)*unit))
        self.assertLess(change(c,p,q,2*S,True)['net'],normal['net'])
        q[3*S]=(1.,2.,.80,1.9)
        self.assertEqual(change(c,p,q,2*S+1)['why'],'stop')
        self.assertEqual(intact([[(1.,2.,.80,1.90)]],1.05)['stop'],1)
        del q[5*S]
        self.assertIsNone(change(c,p,q,2*S+1))
    def test_principal_and_rent_nonreuse(self):
        for a,p in self.anchors:
            e=a['evidence'];v=basis(Candidate(**e),Plan(**a['plan']))
            rate=D(str(e['quote_usdc_price']))
            t=767350 if e['token_program']==TOKEN_2022 else 754475
            cost=(t+754475+50000)*lam
            cap=int((D('.82')-cost)/(unit*max(rate,D(1))))
            floor=math.ceil(D('.42')/(unit*min(rate,D(1))))
            qty=min(cap,max(floor,int(D(e['entry_quote_raw'])/rate)))
            self.assertEqual(v['ticket'],qty)
            self.assertNotEqual(v['ticket'],v['screen'])
            self.assertLessEqual(qty*unit*max(D(1),rate)+cost,D('.82'))
            self.assertEqual(v['single'],'fresh size required')
            loss=qty*unit*min(rate,D(1))*D('.97')-50000*lam
            self.assertEqual(v['required']=='opening stop',loss<=D('.85')*(qty*unit*max(D(1),rate)+cost))
    def test_saved_aggregate(self):
        fn=root/'study.json'
        if not fn.exists():self.skipTest('price collection incomplete')
        asset=json.loads(fn.read_text('utf8'))
        self.assertEqual(asset['tape'],self.meta['sha256'])
        self.assertEqual(asset['skill'],n.sha(machine.MFILE.read_bytes()))
        results=asset['records']
        for row in results:
            if row.get('proxy'):
                self.assertEqual(row['proxy']['open']%300,0)
                self.assertLessEqual(row['stress']['net'],row['proxy']['net']+1e-7)
        for tag,item in asset['totals'].items():
            included=[r for r in results if tag=='all' or (tag!='idle' and r['gates']['base'] and r['gates'][tag])]
            self.assertEqual(item['selected'],len(included))
            priced=[r for r in included if r.get('proxy')]
            for field,variant in [('proxy','proxy'),('stressed','stress'),('locked','locked')]:
                if priced:self.assertAlmostEqual(sum(x[variant]['net'] for x in priced),item[field],8)
            self.assertEqual(item['priced_wallet_exits'],0)
if __name__=='__main__':unittest.main()
