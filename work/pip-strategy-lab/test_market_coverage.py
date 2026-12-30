import unittest
from market_coverage import *

def sample_one(at,price,cycle):
    return dict(at=at,observed_at=at-1,mint="z"*33,pair="p"*36,quote_mint="q"*44,dex_id="dex",price=price,
       yes=sorted(CONTRACT),route_valid=True,impact_pct=.5,approved=False,reference_only=False,
       cycle=cycle,label="a",adverse=False)
def data(*rows,end=5000,now=5000,added=None):
    info,raw=index(rows,1000,end,now,added=added)
    return sample("Earlier",raw,info,"all",15,end,now)

class Market(unittest.TestCase):
    def test_stale_reject(self):
        x=sample_one(1000,100,12)
        for t in (1001,909,None,"30"):
            self.assertFalse(timely(dict(x,observed_at=t)))
        self.assertFalse(timely(dict(x,price=float("inf"))))
    def test_exact(self):
        x=sample_one(1000,100,1)
        early=sample_one(1900,135,2)
        on=sample_one(1901,117,3)
        post=sample_one(1902,140,4)
        q=data(x,early,on,post)
        self.assertEqual(len(q),1)
        self.assertEqual(q[0]["follow"],3)
        self.assertTrue(q[0]['upper'])
        self.assertAlmostEqual(q[0]["move"],17)
    def test_only_same_market(self):
        x=sample_one(1000,100,1)
        y=sample_one(1905,165,2)
        for z in (dict(y,pair='a'*40),dict(y,quote_mint='b'*40),dict(y,dex_id='other'),dict(y,mint='c'*40)):
            self.assertEqual(data(x,z)[0]['state'],"not revisited")
    def test_late(self):
        a=sample_one(1000,100,1)
        self.assertEqual(data(a,sample_one(2021,101,2))[0]['state'],"not revisited")
        self.assertEqual(data(a,sample_one(2020,101,2))[0]["state"],"priced")
    def test_observation_windows(self):
        a=sample_one(1000,100,1)
        self.assertFalse(data(a,end=2020))
        self.assertEqual(data(a,now=2019)[0]['state'],"pending")
        self.assertEqual(len(data(a,sample_one(2000,102,2),sample_one(2021,101,3))),2)
    def test_bounds(self):
        x=[dict(state="not revisited",mint="z",both_risks=False,original_approval=False,route=False),
           dict(state="pending",mint="z",both_risks=True,original_approval=False,route=False),
           dict(state="priced",mint="w",both_risks=False,original_approval=False,route=True,move=18,green=True,upper=True,lower=True)]
        a=combine('a','k',15,x)
        self.assertEqual((a["bound_low"],a["bound_high"]),(50,100))
        self.assertEqual((a["pending"],a["missing"],a["matched"]),(1,1,1))
    def test_history(self):
        a=sample_one(1000,100,1)
        b=sample_one(1200,96,2)
        c=sample_one(1400,92,3)
        h,_=index([a,b,c],1000,1800,2000,added={2:{a["mint"]}})
        self.assertEqual([w["safety"]for v,w in h],[True,False,False])
    def test_partial_route(self):
        a=sample_one(1000,100,1)
        self.assertFalse(verified_market(dict(a,impact_pct=1.00001)))
        self.assertFalse(verified_market(dict(a,reference_only=True)))
        self.assertFalse(verified_market(dict(a,reference_only=True,impact_ok=True,quote_complete=False)))
    def test_price_labels(self):
        base,cases=report_data(DESIGN_END)
        self.assertEqual(len(cases),sum(v["n"]for v in base["stats"]))
        for v in base["stats"]:
            self.assertEqual(v["pending"]+v["missing"]+v["matched"],v["n"])
            self.assertLessEqual(v["upper"],v["lower"])
            self.assertLessEqual(v["lower"],v["green"])
            self.assertLessEqual(v["green"],v["matched"])
        for t,v in base["why"].items():
            self.assertEqual(sum(v["moved"].values()),v["priced"])
            self.assertEqual(sum(v["sizes"].values()),v["priced"])
if __name__=="__main__":unittest.main()
