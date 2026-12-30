"""Synthetic tests use mock values only."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as p

class Timing(unittest.TestCase):
    def setUp(self):
        self.t=p.O(p.BEGIN,2,7,0,"pumpswap",False,1,1,True,False,True,"buy",1,p.WSOL,4,0,False)
        self.d=p.D(2,7,0,"pumpswap","buy_exact_quote_in",0,98,104,1100,1000,0,100,1,100,1,100,1,100,1,100,99)
        self.e=p.Event(p.BEGIN,(1,0),(5,10,3),(4,12,3),(2,3,4,5),"none")
        self.z=p.defaultdict(p.Counter)
    def test_gross_and_remainder(self):
        e=p.event(self.t,self.d,self.z)
        self.assertEqual(e.tag,"formula")
        self.assertTrue(e.equal_fees_wrong_gross)
        self.assertEqual(e.after,(1002,1100,0))
        self.assertEqual(self.z["input"]["correct_fees_wrong_gross_with_residual"],1)
        self.assertEqual(self.z["input"]["curve_identity_errors"],0)
        self.assertEqual(self.z["input"]["multiple_exclusions"],1)
    def test_plain_remainder(self):
        d=self.d._replace(user_quote_amount=100,quote_with_lp_fee=101,token_amount_exact=99,quote_amount_exact=105)
        self.assertEqual(p.event(self.t,d,self.z).tag,"remainder")
        self.assertEqual(p.event(self.t,d._replace(quote_amount_exact=104),self.z).tag,"none")
    def test_gates(self):
        t=self.t
        self.assertEqual(p.candidate(t,self.d),"kept")
        self.assertEqual(p.candidate(t._replace(pool_base_mint=4),self.d),"unbound")
        self.assertEqual(p.candidate(t,self.d._replace(r3_exact=-1000)),"empty")
        self.assertEqual(p.candidate(t._replace(failed=True),None),"failure")
    def test_reference(self):
        e=self.e
        n=e._replace(tx=(1,1),before=(4,9,6))
        self.assertEqual(p.label(None,n),"no_predecessor")
        self.assertEqual(p.label(e,None),"absent")
        self.assertEqual(p.label(e,e),"same_transaction")
        self.assertEqual(p.label(e,n),"priced")
        self.assertEqual(p.label(e,n._replace(tag="formula")),"event_exception")
        self.assertEqual(p.label(e,n._replace(before=(4,10,6))),"reserve_change")
        self.assertEqual(p.label(e,n._replace(vector=(2,3,5,4))),"rate_change")
    def test_edges(self):
        self.assertEqual(p.window(p.LOCK-1),"selection")
        self.assertIsNone(p.window(p.LOCK))
        for k,t in p.WINDOWS.items():
            self.assertIsNone(p.window(t-1))
            self.assertEqual(p.window(t),k)
            self.assertEqual(p.window(t+59),k)
            self.assertIsNone(p.window(t+60))
    def test_lock_and_first_only(self):
        s=p.Selection()
        s.observe(1,self.e,False)
        s.observe(2,self.e,True)
        s.observe(2,self.e._replace(tx=(1,1),tag="formula"),False)
        s.observe(2,self.e._replace(tx=(2,0),ts=p.WINDOWS["buy"]),True)
        s.observe(2,self.e._replace(tx=(3,0),ts=p.WINDOWS["buy"]+1,before=self.e.after),True)
        self.assertEqual(s.order,[2,1])
        self.assertEqual(s.refs["buy"][2],"event_exception")
        self.assertEqual(s.flags[2],False)
        self.assertEqual(s.slots[2],1)
        self.assertEqual(s.txs[2],2)
        self.assertEqual(s.finish()["quotes"]["sell"]["absent"],2)

if __name__=="__main__":unittest.main(verbosity=2)
