import unittest
import next_review as f

BASE=f.m.START+100
def case(sec,approve=False,obs=None,**overrides):
    common=dict(t=BASE+sec,cycle=sec+5,good=True)
    p=dict(**common,real=approve,token='token',pool='pair',digest='h',symbol='A',
           obs=BASE+(sec if obs is None else obs))
    q=dict(**common,approved=approve,tag='token',hash='h',watch=False,market=True,
           y=['a']*(10 if approve else 7),reason='clear' if approve else 'impact')
    p.update(overrides)
    return p,q


class NextTests(unittest.TestCase):
    def test_earliest_pool(self):
        first,_=f.summarize([case(0,True),case(2,pool='other'),case(3,obs=0),
            case(51),case(54,obs=51),case(900,True),case(901)],BASE+1000)['rows']
        self.assertEqual((first['seconds'],first['total'],first['impact'],first['approvals']),(51,2,1,1))
        self.assertEqual((first['first'],first['ready'],first['passed']),(7,True,False))

    def test_dismiss_unavailable(self):
        p,v=case(10)
        a,b=case(25)
        q=f.summarize([case(0,True),(p,dict(v,watch=True)),(a,dict(b,good=False))],BASE+901)['rows'][0]
        self.assertTrue(q['ready'])
        self.assertIsNone(q['first'])
        self.assertEqual(q['total'],0)

    def test_partial(self):
        x=f.summarize([case(0,True),case(12,True)],BASE+120)['rows']
        self.assertFalse(x[0]['ready'])
        self.assertTrue(x[0]['passed'])
        self.assertEqual(len(x),2)

    def test_mismatch(self):
        for bad in (case(12,token='wrong'),case(14,obs=15),case(30),case(15,digest='q')):
            with self.assertRaises(ValueError):f.summarize([bad],BASE+29)
