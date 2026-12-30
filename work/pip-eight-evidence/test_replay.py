import unittest
from types import SimpleNamespace
from decimal import Decimal as F
import replay as r
class ProjectionChecks(unittest.TestCase):
    def test_pinned(self):
        z=r.precheck()
        self.assertTrue(z)
        self.assertTrue(all(len(x)==64 for x in z))
    def test_same_debit(self):
        u=r.finances(.8,r.TOKEN_2022,r.WSOL,50000)
        v=r.finances(.8,r.TOKEN_2022,r.USDC,50000)
        self.assertEqual(u['principal'],703662)
        self.assertEqual(v['principal'],u['principal'])
        self.assertFalse(u['fits'])
        self.assertTrue(v['fits'])
    def test_spl_margin(self):
        u=r.finances(.8,r.TOKEN_PROGRAM,r.WSOL,50000)
        self.assertTrue(u['fits'])
        self.assertLess(u['room'],.001)
    def test_fee_stress(self):
        u=r.finances(.8,r.TOKEN_2022,r.WSOL,21000)
        self.assertTrue(u['fits'])
        self.assertAlmostEqual(.0009991573875,u['room'])
        self.assertFalse(r.finances(.60,r.TOKEN_2022,r.WSOL,21000)['fits'])
    def test_ineligible(self):
        self.assertIsNone(r.finances(.41,r.TOKEN_PROGRAM,r.USDC,50000))
        self.assertIsNone(r.finances(.82,r.TOKEN_PROGRAM,r.WSOL,50000))
        self.assertIsNone(r.finances(.42,None,r.WSOL,50000))
        self.assertIsNone(r.finances(.43,r.TOKEN_2022,None,50000))
    def test_dips(self):
        self.assertTrue(r.dip(SimpleNamespace(closes=[10,8,8.2])))
        for z in ([9,8,10],[7,8,8.1],[10],[10,None,9],[10,9,8]):
            self.assertFalse(r.dip(SimpleNamespace(closes=z)))
    def test_acceleration(self):
        def test(x,y,z):return r.accel(SimpleNamespace(volume_1h=80,volume_5m=x,change_5m=y,change_1h=z))
        self.assertTrue(test(10,.5,25))
        self.assertFalse(test(9,.5,25))
        self.assertFalse(test(10,6.01,25))
        self.assertFalse(test(100,4,26))
        self.assertFalse(test(10,1,None))
    def test_criteria(self):
        obj=SimpleNamespace(macro_at=900,btc_change_pct=0,sol_change_pct=0,volatility_pct=3,
             mint_disabled=True,freeze_disabled=True,closes=[1,1,1.1],price=1.1,change_5m=2,
             change_1h=8,volume_5m=11,volume_1h=40)
        names={'MIGRATION','RUG_GUARD','DEV_WATCHER','POSITION_SIZER','VOLUME_ANALYST','X_SENTIMENT'}
        a=r.condition(obj,names,950,False)
        self.assertTrue(a['trigger'])
        self.assertEqual(a['ideas'],[True,False,True])
        for req in ['RUG_GUARD','DEV_WATCHER','MIGRATION','POSITION_SIZER']:
            self.assertFalse(any(r.condition(obj,names-{req},950,False)['ideas']))
        self.assertFalse(any(r.condition(obj,names,950,True)['ideas']))
        self.assertFalse(any(r.condition(obj,names,1700,False)['ideas']))
    def test_no_auth(self):
        self.assertNotIn('authorized',r.BASE)
        self.assertNotIn('wallet',r.BASE)
        self.assertNotIn('armed',r.BASE)
        self.assertAlmostEqual(r.BASE['cash']+.01*r.BASE['sol_price'],8.)
if __name__=='__main__':unittest.main()
